import { Suspense } from "react";
import { AuthForm } from "@/components/auth-form";

export default function SignUpPage() {
  return (
    <section className="auth-card">
      <h1>Create your account</h1>
      <p>Save dramas and get your own picks.</p>
      <Suspense fallback={<p className="muted">Loading…</p>}>
        <AuthForm mode="signup" />
      </Suspense>
    </section>
  );
}
