"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChangeEvent, FormEvent, useEffect, useState } from "react";
import { ChevronRight } from "lucide-react";
import { defaultWrappedYear } from "@/lib/wrapped";
import { useAuth } from "@/components/auth-provider";
import { InstallApp } from "@/components/install-app";
import { ShareList } from "@/components/share-list";
import { WatchLife } from "@/components/watch-life";
import {
  deleteMyAccount,
  getMyAccountProfile,
  updateMyAccountProfile,
} from "@/lib/api";
import type { AccountProfileResponse } from "@/lib/types";
import { IS_MOCK_MODE } from "@/lib/data-mode";

const ALLOWED_AVATAR_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_AVATAR_SIZE = 2 * 1024 * 1024;

function readableError(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

export function AccountPanel({
  email,
  displayName: initialDisplayName,
}: {
  email: string;
  displayName: string;
}) {
  const router = useRouter();
  const { user, supabase, signOut, getAccessToken } = useAuth();
  const wrappedYear = defaultWrappedYear();
  const [account, setAccount] = useState<AccountProfileResponse | null>(null);
  const [displayName, setDisplayName] = useState(initialDisplayName);
  const [avatarFile, setAvatarFile] = useState<File | null>(null);
  const [avatarPreview, setAvatarPreview] = useState("");
  const [loading, setLoading] = useState(true);
  const [profilePending, setProfilePending] = useState(false);
  const [profileMessage, setProfileMessage] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [passwordPending, setPasswordPending] = useState(false);
  const [passwordMessage, setPasswordMessage] = useState("");
  const [logoutPending, setLogoutPending] = useState(false);
  const [deleteConfirmation, setDeleteConfirmation] = useState("");
  const [deletePending, setDeletePending] = useState(false);
  const [deleteMessage, setDeleteMessage] = useState("");

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    void (async () => {
      try {
        const accessToken = await getAccessToken();
        if (!accessToken) throw new Error("Your session has expired. Please sign in again.");
        const response = await getMyAccountProfile(accessToken, controller.signal);
        if (!active) return;
        setAccount(response);
        setDisplayName(response.profile.display_name || initialDisplayName);
      } catch (error) {
        if (active && !controller.signal.aborted) {
          setProfileMessage(readableError(error, "Could not load your account."));
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
      controller.abort();
    };
  }, [getAccessToken, initialDisplayName]);

  useEffect(() => {
    return () => {
      if (avatarPreview) URL.revokeObjectURL(avatarPreview);
    };
  }, [avatarPreview]);

  function selectAvatar(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    setProfileMessage("");
    if (!file) {
      setAvatarFile(null);
      setAvatarPreview("");
      return;
    }
    if (!ALLOWED_AVATAR_TYPES.includes(file.type)) {
      setAvatarFile(null);
      setAvatarPreview("");
      setProfileMessage("Choose a JPEG, PNG, or WebP image.");
      event.target.value = "";
      return;
    }
    if (file.size > MAX_AVATAR_SIZE) {
      setAvatarFile(null);
      setAvatarPreview("");
      setProfileMessage("Avatar images must be 2 MB or smaller.");
      event.target.value = "";
      return;
    }
    setAvatarFile(file);
    setAvatarPreview(URL.createObjectURL(file));
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user) return;
    const cleanedName = displayName.trim().replace(/\s+/g, " ");
    if (!cleanedName) {
      setProfileMessage("Display name cannot be empty.");
      return;
    }
    setProfilePending(true);
    setProfileMessage("");
    try {
      const accessToken = await getAccessToken();
      if (!accessToken) throw new Error("Your session has expired. Please sign in again.");
      let avatarPath = account?.profile.avatar_path ?? null;
      if (avatarFile) {
        avatarPath = `${user.id}/avatar`;
        if (!IS_MOCK_MODE) {
          const { error } = await supabase.storage
            .from("avatars")
            .upload(avatarPath, avatarFile, {
              upsert: true,
              contentType: avatarFile.type,
              cacheControl: "3600",
            });
          if (error) throw error;
        }
      }
      let response = await updateMyAccountProfile(accessToken, {
        display_name: cleanedName,
        avatar_path: avatarPath,
      });
      if (IS_MOCK_MODE) {
        if (avatarPreview) {
          response = {
            ...response,
            profile: { ...response.profile, avatar_url: avatarPreview },
          };
        }
      } else {
        const { error: metadataError } = await supabase.auth.updateUser({
          data: { display_name: cleanedName },
        });
        if (metadataError) throw metadataError;
      }
      setAccount(response);
      setDisplayName(response.profile.display_name || cleanedName);
      setAvatarFile(null);
      if (!IS_MOCK_MODE) setAvatarPreview("");
      setProfileMessage("Profile updated.");
      router.refresh();
    } catch (error) {
      setProfileMessage(readableError(error, "Could not update your profile."));
    } finally {
      setProfilePending(false);
    }
  }

  async function removeAvatar() {
    if (!account?.profile.avatar_path) return;
    setProfilePending(true);
    setProfileMessage("");
    try {
      const accessToken = await getAccessToken();
      if (!accessToken) throw new Error("Your session has expired. Please sign in again.");
      const response = await updateMyAccountProfile(accessToken, { avatar_path: null });
      setAccount(response);
      setAvatarFile(null);
      setAvatarPreview("");
      setProfileMessage("Avatar removed.");
    } catch (error) {
      setProfileMessage(readableError(error, "Could not remove your avatar."));
    } finally {
      setProfilePending(false);
    }
  }

  async function updatePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPasswordMessage("");
    if (newPassword.length < 8) {
      setPasswordMessage("Use at least eight characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordMessage("The passwords do not match.");
      return;
    }
    setPasswordPending(true);
    if (IS_MOCK_MODE) {
      await new Promise((resolve) => setTimeout(resolve, 180));
      setPasswordPending(false);
      setNewPassword("");
      setConfirmPassword("");
      setPasswordMessage("Password updated in this mock preview.");
      return;
    }
    const { error } = await supabase.auth.updateUser({ password: newPassword });
    setPasswordPending(false);
    if (error) {
      setPasswordMessage(error.message);
      return;
    }
    setNewPassword("");
    setConfirmPassword("");
    setPasswordMessage("Password updated.");
  }

  async function logout() {
    setLogoutPending(true);
    setProfileMessage("");
    try {
      await signOut();
      router.replace("/");
      router.refresh();
    } catch (error) {
      setProfileMessage(readableError(error, "Could not sign out."));
      setLogoutPending(false);
    }
  }

  async function deleteAccount() {
    if (deleteConfirmation !== "DELETE") {
      setDeleteMessage('Type "DELETE" to confirm.');
      return;
    }
    setDeletePending(true);
    setDeleteMessage("");
    try {
      const accessToken = await getAccessToken();
      if (!accessToken) throw new Error("Your session has expired. Please sign in again.");
      await deleteMyAccount(accessToken);
      if (IS_MOCK_MODE) await signOut();
      else await supabase.auth.signOut({ scope: "local" });
      localStorage.removeItem("seoulmate:watchlist");
      router.replace("/");
      router.refresh();
    } catch (error) {
      setDeleteMessage(readableError(error, "Could not delete your account."));
      setDeletePending(false);
    }
  }

  const profile = account?.profile;
  const statistics = account?.statistics;
  const avatarSrc = avatarPreview || (
    profile?.avatar_url ? `${profile.avatar_url}?v=${encodeURIComponent(profile.updated_at)}` : ""
  );

  const name = profile?.display_name || displayName;

  return (
    <>
      <header className="account-head">
        <div className="account-avatar" aria-hidden="true">
          {avatarSrc ? (
            <Image src={avatarSrc} alt="" width={96} height={96} unoptimized />
          ) : (
            <span>{name.charAt(0).toUpperCase()}</span>
          )}
        </div>
        <div>
          <h1>{name}</h1>
          <p>{email}</p>
        </div>
      </header>

      <dl className="account-numbers" aria-busy={loading}>
        {[
          ["saved", statistics?.saved_total],
          ["watched", statistics?.completed],
          ["your average", statistics?.average_rating],
        ].map(([label, value]) => (
          <div key={label}><dt>{label}</dt><dd>{value ?? "–"}</dd></div>
        ))}
      </dl>

      <WatchLife />

      <section className="screen-head account-share">
        <h2>Share my list</h2>
        <ShareList />
      </section>

      <InstallApp />

      <nav className="menu-list" aria-label="Your pages">
        <Link href="/profile">
          <span><strong>My taste</strong><small>Genres, actors and stories you love</small></span>
          <ChevronRight size={20} aria-hidden="true" />
        </Link>
        <Link href="/fusion">
          <span><strong>Watch together</strong><small>Find a drama for two</small></span>
          <ChevronRight size={20} aria-hidden="true" />
        </Link>
        <Link href={`/wrapped/${wrappedYear}`}>
          <span><strong>My {wrappedYear} Wrapped</strong><small>Your year in K-dramas</small></span>
          <ChevronRight size={20} aria-hidden="true" />
        </Link>
      </nav>

      <div className="menu-list">
        <details>
          <summary><strong>Name and photo</strong><ChevronRight size={20} aria-hidden="true" /></summary>
          <form className="screen-form" onSubmit={saveProfile}>
            <label><span>Your name</span><input className="text-input" value={displayName} onChange={(event) => setDisplayName(event.target.value)} maxLength={100} required /></label>
            <label><span>Your photo</span><input className="text-input file-input" type="file" accept="image/jpeg,image/png,image/webp" onChange={selectAvatar} /><small>JPEG, PNG or WebP, up to 2 MB</small></label>
            <div className="form-actions">
              <button className="primary-button" type="submit" disabled={profilePending || loading}>{profilePending ? "Saving…" : "Save"}</button>
              {profile?.avatar_path && <button className="outline-button" type="button" onClick={removeAvatar} disabled={profilePending}>Remove photo</button>}
            </div>
          </form>
        </details>
        <details>
          <summary><strong>Change password</strong><ChevronRight size={20} aria-hidden="true" /></summary>
          <form className="screen-form" onSubmit={updatePassword}>
            <label><span>New password</span><input className="text-input" type="password" autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} minLength={8} required /><small>At least 8 characters</small></label>
            <label><span>New password again</span><input className="text-input" type="password" autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} minLength={8} required /></label>
            <div className="form-actions">
              <button className="primary-button" type="submit" disabled={passwordPending}>{passwordPending ? "Saving…" : "Change password"}</button>
            </div>
            {passwordMessage && <p className="form-message" role="status">{passwordMessage}</p>}
          </form>
        </details>
        <button type="button" onClick={logout} disabled={logoutPending}>
          <strong>{logoutPending ? "Signing out…" : "Sign out"}</strong>
          <ChevronRight size={20} aria-hidden="true" />
        </button>
        <details className="menu-danger">
          <summary><strong>Delete my account</strong><ChevronRight size={20} aria-hidden="true" /></summary>
          <div className="screen-form">
            <p>This removes your account, list, ratings, taste, photo, posts and comments for good. Encrypted backups are deleted within four weeks.</p>
            <label><span>Type DELETE to confirm</span><input className="text-input" value={deleteConfirmation} onChange={(event) => setDeleteConfirmation(event.target.value)} autoComplete="off" /></label>
            <div className="form-actions">
              <button className="outline-button" type="button" onClick={deleteAccount} disabled={deletePending}>{deletePending ? "Deleting…" : "Delete my account"}</button>
            </div>
            {deleteMessage && <p className="form-error" role="alert">{deleteMessage}</p>}
          </div>
        </details>
      </div>
      {/* Outside the closed sections: loading and signing out report here too. */}
      {profileMessage && <p className="form-message" role="status">{profileMessage}</p>}
    </>
  );
}
