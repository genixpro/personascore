/** Local accounts and OIDC share the sign-in screen and the same server-issued session. */
import { useState } from "react";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Form, TextField } from "@/general/frontend/ui/forms/fields";
import { SignInPage } from "./SignInPage";

export function InstallationSignIn({ oidc }: { oidc: boolean }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function login() {
    setPending(true);
    setError(null);
    // The server sets an HttpOnly cookie; reloading clears any cached identity from the previous session.
    try {
      const result = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      if (result.ok) window.location.reload();
      else
        setError(
          result.status === 401 ? "Email or password is incorrect." : "Sign-in is unavailable. Try again later.",
        );
    } catch {
      setError("Could not reach the server.");
    } finally {
      // Discard the submitted password before another attempt.
      setPending(false);
      setPassword("");
    }
  }
  return (
    <SignInPage providers={[]} busy={null} onSignIn={() => {}} error={error}>
      {oidc ? (
        <Button variant="pri" onPress={() => window.location.assign("/api/auth/oidc/start")}>
          Sign in with your identity provider
        </Button>
      ) : (
        <Form
          className="signin-email"
          onSubmit={(event) => {
            event.preventDefault();
            void login();
          }}
        >
          <TextField label="Email" type="email" autoComplete="username" value={email} onChange={setEmail} isRequired />
          <TextField
            label="Password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={setPassword}
            isRequired
          />
          <Button type="submit" variant="pri" isPending={pending}>
            Sign in
          </Button>
        </Form>
      )}
    </SignInPage>
  );
}
