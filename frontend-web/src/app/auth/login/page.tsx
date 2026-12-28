import { Suspense } from "react";
import { AuthForm } from "@/components/auth-form";

export default function LoginPage() {
  return (
    <section className="auth-card">
      <h1>Welcome back</h1>
      <p>Sign in to see your list.</p>
      <Suspense fallback={<p className="muted">Loading…</p>}>
        <AuthForm mode="login" />
      </Suspense>
    </section>
  );
}
