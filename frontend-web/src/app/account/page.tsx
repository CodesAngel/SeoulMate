import { redirect } from "next/navigation";
import { AccountPanel } from "@/components/account-panel";
import { createClient } from "@/lib/supabase/server";
import { IS_MOCK_MODE } from "@/lib/data-mode";
import { MOCK_USER_EMAIL, MOCK_USER_NAME } from "@/lib/mock-data";

export default async function AccountPage() {
  if (IS_MOCK_MODE) {
    return <div className="shell screen screen-narrow"><AccountPanel email={MOCK_USER_EMAIL} displayName={MOCK_USER_NAME} /></div>;
  }
  const supabase = await createClient();
  const { data, error } = await supabase.auth.getClaims();
  if (error || !data?.claims?.sub) redirect("/auth/login");

  const claims = data.claims;
  const email = typeof claims.email === "string" ? claims.email : "Signed-in user";
  const metadata = claims.user_metadata;
  const displayName =
    metadata && typeof metadata === "object" && "display_name" in metadata && typeof metadata.display_name === "string"
      ? metadata.display_name
      : email.split("@")[0];

  return <div className="shell screen screen-narrow"><AccountPanel email={email} displayName={displayName} /></div>;
}
