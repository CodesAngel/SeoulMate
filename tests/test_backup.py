"""scripts/backup.py without a database or network: names, retention, passphrase, URLs, upload rules.

The Hugging Face side runs against a fake; the real round trip is tests/integration/test_backup_roundtrip.py.
"""

import hashlib
import inspect
import io
import sys
import tarfile
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import backup
from backup import BackupError

NOW = datetime(2026, 12, 29, 20, 41, tzinfo=timezone.utc)  # a Tuesday
REPO = "someone/backups"


def name_at(days_ago: float) -> str:
    return backup.backup_name(NOW - timedelta(days=days_ago))


# --- names and retention

def test_name_pattern_is_exact():
    assert backup.backup_name(NOW) == "seoulmate-2026-12-29T2041Z.tar.gpg"
    assert backup.backup_time("seoulmate-2026-12-29T2041Z.tar.gpg") == NOW.replace(second=0)
    for other in ("README.md", "seoulmate-2026-12-29T2041Z.tar", "x/seoulmate-2026-12-29T2041Z.tar.gpg",
                  "seoulmate-2026-12-29T2041Z.tar.gpg.bak", "seoulmate-2026-13-29T2041Z.tar.gpg",
                  "seoulmate-2026-12-29T2041Z.tar.gpg\n", "seoulmate-*.tar.gpg"):
        assert backup.backup_time(other) is None, other


def test_retention_keeps_seven_days_and_four_weeks():
    names = [name_at(days) for days in range(60)] + ["README.md", "notes.tar.gpg"]
    old = backup.copies_to_delete(names, NOW)
    kept = [name for name in names if name not in old]
    # 7 days (23 to 29 December), then the Sundays that end the weeks before.
    assert kept == [*(name_at(d) for d in range(7)), name_at(9), name_at(16), "README.md", "notes.tar.gpg"]


def test_several_copies_on_one_day_do_not_push_out_older_days():
    today = [name_at(minutes / 1440) for minutes in range(10)]
    old = backup.copies_to_delete([*today, name_at(1), name_at(5)], NOW)
    assert sorted(old) == sorted(today[1:])


def test_nothing_is_kept_longer_than_four_weeks():
    for start in range(7):  # every weekday
        now = NOW + timedelta(days=start)
        names = [backup.backup_name(now - timedelta(days=d)) for d in range(0, 90, 3)]
        kept = set(names) - set(backup.copies_to_delete(names, now))
        assert min(backup.backup_time(n) for n in kept) >= now - timedelta(days=28, minutes=1)
    # Also after a long gap, when old copies are among the seven newest.
    assert backup.copies_to_delete([name_at(0), name_at(40)], NOW) == [name_at(40)]


def test_retention_across_new_year():
    now = datetime(2027, 1, 5, 20, 41, tzinfo=timezone.utc)
    names = [backup.backup_name(now - timedelta(days=d)) for d in range(40)]
    kept = [backup.backup_time(n).date().isoformat() for n in names if n not in backup.copies_to_delete(names, now)]
    assert kept == ["2027-01-05", "2027-01-04", "2027-01-03", "2027-01-02", "2027-01-01", "2026-12-31",
                    "2026-12-30", "2026-12-27", "2026-12-20"]


# --- passphrase and URLs

def test_passphrase_rule(monkeypatch):
    good = "twenty characters ok"
    assert backup.check_passphrase(good + "\n") == good
    for bad in ("", "short", "x" * 19, " " * 30, "two lines of text\nare not one line"):
        with pytest.raises(BackupError):
            backup.check_passphrase(bad)
    monkeypatch.setenv("BACKUP_PASSPHRASE", "too short")
    with pytest.raises(BackupError, match="at least 20"):
        backup.read_passphrase(None)


def test_url_in_sqlalchemy_form():
    parsed = backup.parse_url(
        "postgresql+psycopg://postgres.abc:p%40ss%2Fword@aws-1.pooler.supabase.com:5432/postgres?sslmode=require", "X")
    assert parsed["password"] == "p@ss/word"
    assert (parsed["user"], parsed["host"], parsed["port"]) == ("postgres.abc", "aws-1.pooler.supabase.com", "5432")
    env = backup.child_env(parsed)
    assert env["PGPASSWORD"] == "p@ss/word" and env["PGDATABASE"] == "postgres" and env["PGSSLMODE"] == "require"


def test_url_rules():
    assert backup.parse_url("postgresql://u:p@db.example.com/x", "X")["sslmode"] == "require"
    assert "sslmode" not in backup.parse_url("postgresql://u:p@localhost:5432/x", "X")
    for bad in ("postgresql://u:secret@db.example.com:6543/x", "postgresql://u:secret@db.example.com/x?sslmode=disable",
                "postgresql://u:secret@db.example.com/x?options=y", "mysql://u:secret@db/x", "secret"):
        with pytest.raises(BackupError) as error:
            backup.parse_url(bad, "X")
        assert "secret" not in str(error.value)


def test_programs_get_no_secrets(monkeypatch):
    for name in (*backup.SECRETS, "PGPASSWORD", "PGSERVICE"):
        monkeypatch.setenv(name, "value")
    assert not {*backup.SECRETS, "PGPASSWORD", "PGSERVICE"} & set(backup.child_env())


def test_unexpected_errors_are_not_printed(monkeypatch, capsys):
    def explode(_options):
        raise ValueError("mina@example.com")

    monkeypatch.setattr(backup, "command_extract", explode)
    assert backup.main(["extract", "a", "b"]) == 1
    printed = capsys.readouterr().out
    assert "ValueError" in printed and "mina" not in printed


# --- upload and clean-up

class FakeHub:
    """The few HfApi methods we use. Like the real one, content outlives the file that named it."""

    def __init__(self, names=(), private=True, exists=True):
        self.private, self.exists, self.calls = private, exists, []
        self.files, self.store = {}, {}
        for name in names:
            self._add(name, name.encode())

    def _add(self, name, content):
        oid = hashlib.sha256(content).hexdigest()
        self.files[name] = SimpleNamespace(path=name, size=len(content), lfs=SimpleNamespace(sha256=oid))
        self.store[oid] = SimpleNamespace(filename=name, oid=oid, file_oid=oid)

    def repo_info(self, repo_id, *, repo_type=None):
        if not self.exists:
            raise sys.modules["huggingface_hub.errors"].RepositoryNotFoundError()
        return SimpleNamespace(private=self.private)

    def create_repo(self, repo_id, *, repo_type=None, private=None):
        self.calls.append("create")
        self.exists, self.private = True, private

    def upload_file(self, *, path_or_fileobj, path_in_repo, repo_id, repo_type=None, commit_message=None):
        self.calls.append("upload")
        self._add(path_in_repo, Path(path_or_fileobj).read_bytes())

    def list_repo_tree(self, repo_id, *, repo_type=None):
        return [SimpleNamespace(path="folder"), *self.files.values()]

    def delete_files(self, repo_id, delete_patterns, *, repo_type=None, commit_message=None):
        self.calls.append("delete")
        for name in delete_patterns:
            del self.files[name]

    def super_squash_history(self, repo_id, *, commit_message=None, repo_type=None):
        self.calls.append("squash")

    def list_lfs_files(self, repo_id, *, repo_type=None):
        return iter(self.store.values())

    def permanently_delete_lfs_files(self, repo_id, lfs_files, *, repo_type=None):
        self.calls.append("purge")
        for item in list(lfs_files):
            del self.store[item.file_oid]


@pytest.fixture(autouse=True)
def hub_errors(monkeypatch):
    """The tests don't need huggingface_hub installed: only this one class of it."""
    module = types.ModuleType("huggingface_hub.errors")
    module.RepositoryNotFoundError = type("RepositoryNotFoundError", (Exception,), {})
    monkeypatch.setitem(sys.modules, "huggingface_hub", types.ModuleType("huggingface_hub"))
    monkeypatch.setitem(sys.modules, "huggingface_hub.errors", module)


@pytest.fixture
def new_copy(tmp_path):
    path = tmp_path / backup.backup_name(NOW)
    path.write_bytes(b"encrypted")
    return path


def test_the_fake_matches_the_real_api(monkeypatch):
    monkeypatch.undo()  # the real package, if this computer has it
    real = pytest.importorskip("huggingface_hub").HfApi
    for name, method in vars(FakeHub).items():
        if not name.startswith("_"):
            theirs = inspect.signature(getattr(real, name)).parameters
            for parameter in inspect.signature(method).parameters.values():
                assert parameter.name in theirs and theirs[parameter.name].kind == parameter.kind, (name, parameter)


def test_a_missing_dataset_is_created_private(new_copy):
    hub = FakeHub(exists=False)
    backup.upload(hub, REPO, new_copy)
    assert hub.calls == ["create", "upload"] and hub.private is True


@pytest.mark.parametrize("private", [False, None])
def test_no_upload_to_a_public_dataset(new_copy, private):
    hub = FakeHub(private=private)
    with pytest.raises(BackupError, match="not private"):
        backup.upload(hub, REPO, new_copy)
    assert hub.calls == []


def test_an_upload_that_did_not_arrive_is_an_error(new_copy):
    hub = FakeHub()
    hub.upload_file = lambda **_kwargs: None
    with pytest.raises(BackupError, match="not listed"):
        backup.upload(hub, REPO, new_copy)
    hub = FakeHub()
    hub.upload_file = lambda **kwargs: hub._add(kwargs["path_in_repo"], b"cut offff")  # same size
    with pytest.raises(BackupError, match="not listed"):
        backup.upload(hub, REPO, new_copy)


def test_old_copies_go_for_good_and_other_files_stay(new_copy):
    names = [name_at(days) for days in range(1, 45)]
    hub = FakeHub([*names, "README.md", "other.tar.gpg"])
    backup.upload(hub, REPO, new_copy)
    removed = backup.prune(hub, REPO, new_copy.name, NOW)
    assert hub.calls == ["upload", "delete", "squash", "purge"]
    assert sorted(hub.files) == sorted([*(name_at(d) for d in (0, 1, 2, 3, 4, 5, 6, 9, 16)), "README.md", "other.tar.gpg"])
    assert removed == 45 - 9
    # Nothing of the deleted copies is left in the file store either.
    assert {item.filename for item in hub.store.values()} == set(hub.files)


def test_nothing_is_deleted_without_the_new_copy(new_copy):
    hub = FakeHub([name_at(days) for days in range(1, 45)])
    with pytest.raises(BackupError, match="no old copy was removed"):
        backup.prune(hub, REPO, new_copy.name, NOW)
    assert hub.calls == []


def test_clean_up_finishes_what_an_earlier_run_left(new_copy):
    hub = FakeHub([name_at(1), name_at(50)])
    del hub.files[name_at(50)]
    backup.upload(hub, REPO, new_copy)
    assert backup.prune(hub, REPO, new_copy.name, NOW) == 0
    assert hub.calls == ["upload", "squash", "purge"]
    assert {item.filename for item in hub.store.values()} == {name_at(1), new_copy.name}
    # And with nothing left to do, the history is left alone.
    hub.calls.clear()
    backup.prune(hub, REPO, new_copy.name, NOW)
    assert hub.calls == []


def test_no_permanent_delete_when_the_stored_files_are_unclear(new_copy):
    hub = FakeHub([name_at(1), name_at(50)])
    backup.upload(hub, REPO, new_copy)
    for item in hub.store.values():
        item.oid = item.file_oid = "something else"
    with pytest.raises(BackupError, match="nothing was deleted for good"):
        backup.prune(hub, REPO, new_copy.name, NOW)
    assert "purge" not in hub.calls


# --- the order of a whole run

@pytest.fixture
def steps(monkeypatch, tmp_path):
    """make_backup with every outside step replaced; returns a function that runs it."""
    done = []
    manifest = {"rows": {"public.dramas": 5, "auth.users": 2}}

    def step(name, result=None):
        def run(*_args, **_kwargs):
            done.append(name)
            return result
        return run

    monkeypatch.setattr(backup, "dump_database", step("dump", (manifest, [])))
    monkeypatch.setattr(backup, "collect_side_parts", step("side", []))
    monkeypatch.setattr(backup, "pack", lambda _folder, content, target: (done.append("pack"), target.write_bytes(b"x"),
                                                                          manifest.update(content)))
    monkeypatch.setattr(backup, "encrypt", lambda _plain, target, _p: (done.append("encrypt"), target.write_bytes(b"y")))
    monkeypatch.setattr(backup, "unpack", lambda *_args: dict(manifest))
    monkeypatch.setattr(backup, "restore_database", step("restore"))
    monkeypatch.setattr(backup, "upload", step("upload"))
    monkeypatch.setattr(backup, "prune", step("prune", 0))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))

    def run():
        done.clear()
        (tmp_path / "work").mkdir(exist_ok=True)
        for old in (tmp_path / "work").iterdir():
            backup.shutil.rmtree(old) if old.is_dir() else old.unlink()
        return backup.make_backup({}, {}, "p" * 20, tmp_path / "work", None, REPO, None, 0.0), list(done)

    return run


def test_order_of_a_run_and_its_summary(steps, tmp_path):
    assert steps() == (0, ["dump", "side", "pack", "encrypt", "restore", "upload", "prune"])
    summary = (tmp_path / "summary.md").read_text()
    assert "Tables: 2" in summary and "Rows: 7" in summary
    assert "users" not in summary  # numbers only, no list of tables


def test_a_failed_check_stops_before_the_upload(steps, monkeypatch):
    done = []
    monkeypatch.setattr(backup, "restore_database", lambda *_a: (_ for _ in ()).throw(BackupError("differs")))
    monkeypatch.setattr(backup, "upload", lambda *_a: done.append("upload"))
    with pytest.raises(BackupError, match="differs"):
        steps()
    assert done == []


def test_a_failed_upload_deletes_nothing(steps, monkeypatch):
    done = []
    monkeypatch.setattr(backup, "upload", lambda *_a: (_ for _ in ()).throw(BackupError("no upload")))
    monkeypatch.setattr(backup, "prune", lambda *_a: done.append("prune"))
    with pytest.raises(BackupError, match="no upload"):
        steps()
    assert done == []


def test_missing_side_parts_still_save_the_database_but_fail_the_run(steps, monkeypatch, capsys):
    monkeypatch.setattr(backup, "collect_side_parts", lambda *_a: ["The taste profiles could not be copied."])
    code, done = steps()
    assert code == 1 and "upload" in done
    assert "taste profiles could not be copied" in capsys.readouterr().out


# --- avatars and taste profiles

class FakeStorage:
    def __init__(self, content):
        self.content, self.asked, self.sent = content, [], []

    def get(self, url, timeout):
        self.asked.append(url)
        name = url.split("/avatars/")[1].split("?")[0]
        body = self.content.get(name)
        return SimpleNamespace(status_code=200 if body else 400, content=body or b"")

    def post(self, url, headers, data, timeout):
        self.sent.append((url.split("/avatars/")[1], headers["Content-Type"], data))
        return SimpleNamespace(status_code=200)


JPEG, PNG = b"\xff\xd8\xff\xe0 picture", b"\x89PNG\r\n\x1a\n picture"


def test_avatars_there_and_back(tmp_path):
    storage = FakeStorage({"u1/avatar": JPEG, "u2/avatar": PNG})
    missing = backup.fetch_avatars(storage, "https://x.supabase.co/", ["u1/avatar", "u2/avatar", "u3/avatar"],
                                   tmp_path / "avatars.tar")
    assert missing == ["u3/avatar"]
    assert backup.upload_avatars(storage, "https://y.supabase.co", "key", tmp_path / "avatars.tar") == (2, 0)
    assert storage.sent == [("u1/avatar", "image/jpeg", JPEG), ("u2/avatar", "image/png", PNG)]


@pytest.mark.parametrize("deleted", [True, False])
def test_an_avatar_deleted_meanwhile_is_no_problem(tmp_path, monkeypatch, deleted):
    monkeypatch.setattr(backup, "fetch_avatars", lambda *_a: ["u1/avatar"])
    monkeypatch.setattr(backup, "still_there", lambda *_a: not deleted)
    monkeypatch.setattr(backup, "fetch_profiles", lambda _target: True)
    problems = backup.collect_side_parts({}, ["u1/avatar"], tmp_path)
    assert len(problems) == (0 if deleted else 1) and "u1" not in str(problems)


def profiles_tar(path, names):
    with tarfile.open(path, "w") as archive:
        for name in names:
            member = tarfile.TarInfo(name)
            member.size = 2000
            archive.addfile(member, io.BytesIO(b"{" * 2000))


def test_taste_profiles_must_be_complete(tmp_path):
    path = tmp_path / "user_profiles.tar"
    profiles_tar(path, ["user_profiles/a.json", "user_profiles/b.json"])
    assert backup.check_profiles(path)
    for cut in (0, 700, 2560, 5000):  # the connection broke off, also exactly between two files
        path.write_bytes(path.read_bytes()[:cut])
        assert not backup.check_profiles(path)
        profiles_tar(path, ["user_profiles/a.json", "user_profiles/b.json"])
    for wrong in ("other/a.json", "user_profiles/../../a"):
        profiles_tar(path, [wrong])
        assert not backup.check_profiles(path)


def test_taste_profiles_over_ssh(tmp_path, monkeypatch):
    """A stand-in for ssh runs the remote command here, in a folder like the server's."""
    home = tmp_path / "home"
    folder = home / "SeoulMate/backend/runtime_data/user_profiles"
    folder.mkdir(parents=True)
    (folder / "a.json").write_text("{}")
    (folder / "b.json.tmp").write_text("half a fi")
    programs = tmp_path / "bin"
    programs.mkdir()
    fake = programs / "ssh"
    fake.write_text(f'#!/bin/bash\ncd {home}\nexec bash -c "${{@: -1}}"\n')
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{programs}:{backup.os.environ['PATH']}")
    for name in ("VM_HOST", "VM_USER", "VM_SSH_KEY_FILE"):
        monkeypatch.setenv(name, "x")
    target = tmp_path / "user_profiles.tar"
    assert backup.fetch_profiles(target)
    with tarfile.open(target) as archive:
        assert archive.getnames() == ["user_profiles", "user_profiles/a.json"]
    folder.rename(folder.with_name("gone"))
    assert not backup.fetch_profiles(target)
    monkeypatch.delenv("VM_HOST")
    assert not backup.fetch_profiles(target)
