// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * The sign-in gate: who may see the app, how sign-in failures read, and that one account's data is never shown to
 * another. Firebase is replaced by a fake that the tests drive (signed in, signed out, popup outcomes); nothing
 * reaches Google or the server.
 */
import { act, render, screen } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import userEvent from "@testing-library/user-event";
import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { authHeaders, keys, reportUnauthorized } from "@/general/frontend/backend_api/client";
import type { ConfigOut } from "@/general/frontend/backend_api/types";
import { newQueryClient } from "@/general/frontend/ui/testing";
import { AuthProvider, useSession } from "./AuthProvider";

/** A stand-in for a Firebase user: what the provider reads from one. */
interface FakeUser {
  uid: string;
  email: string | null;
  displayName: string | null;
  getIdToken: (forceRefresh?: boolean) => Promise<string>;
  emailVerified: boolean;
  providerData: { providerId: string }[];
}

/** The fake Firebase's state, reset before each test: the auth listener and the popup's outcome. */
const fb = vi.hoisted(() => ({
  listener: null as ((u: unknown) => void) | null,
  onError: null as ((e: Error) => void) | null,
  auth: { currentUser: null } as { currentUser: unknown },
  // Called with the provider the popup was opened for, so a test can tell Google from Microsoft.
  popup: vi.fn<(provider: unknown) => Promise<{ user: unknown } | void>>(),
  // The Microsoft credential Firebase hands back when an email already has an account, and the link call.
  pendingCredential: { providerId: "microsoft.com", pending: true },
  link: vi.fn<(user: unknown, credential: unknown) => Promise<void>>(),
  signOut: vi.fn<() => Promise<void>>(),
  signInEmail: vi.fn<() => Promise<{ user: FakeUser }>>(),
  createEmail: vi.fn<() => Promise<{ user: FakeUser }>>(),
  verify: vi.fn<() => Promise<void>>(),
  reset: vi.fn<() => Promise<void>>(),
  reload: vi.fn<() => void>(),
  reauthenticate: vi.fn<() => Promise<{ user: FakeUser }>>(),
  // The options the app was started with, to check the API's config reaches the SDK under the SDK's names.
  initialized: vi.fn<(options: unknown) => void>(),
}));

vi.mock("firebase/app", () => ({
  initializeApp: (options: unknown) => {
    fb.initialized(options);
    return {};
  },
  getApps: () => [],
  getApp: () => ({}),
}));
vi.mock("firebase/auth", () => ({
  getAuth: () => fb.auth,
  onAuthStateChanged: (_a: unknown, next: (u: unknown) => void, error: (e: Error) => void) => {
    fb.listener = next;
    fb.onError = error;
    return () => {
      fb.listener = null;
    };
  },
  GoogleAuthProvider: class {
    providerId = "google.com";
  },
  // Firebase's generic OAuth provider, which Microsoft sign-in uses; it keeps its id and any custom parameters.
  OAuthProvider: class {
    static credentialFromError() {
      return fb.pendingCredential;
    }
    params: Record<string, string> = {};
    constructor(readonly providerId: string) {}
    setCustomParameters(p: Record<string, string>) {
      this.params = p;
    }
  },
  signInWithEmailAndPassword: fb.signInEmail,
  createUserWithEmailAndPassword: fb.createEmail,
  sendEmailVerification: fb.verify,
  sendPasswordResetEmail: fb.reset,
  reload: fb.reload,
  reauthenticateWithPopup: fb.reauthenticate,
  EmailAuthProvider: { credential: (email: string, password: string) => ({ email, password }) },
  signInWithPopup: (_auth: unknown, provider: unknown) => fb.popup(provider),
  signOut: () => fb.signOut(),
  linkWithCredential: (user: unknown, credential: unknown) => fb.link(user, credential),
}));

function config(devUser: string | null): ConfigOut {
  return {
    firebase: { api_key: "test", auth_domain: "test.invalid", project_id: "test", app_id: "test" }, // pragma: allowlist secret
    auth_dev_user: devUser,
    events_origin: null,
  };
}

/** What a signed-in screen sees of the session. */
function Inside() {
  const s = useSession();
  return (
    <div>
      <output aria-label="Signed in as">{`${s.mode}:${s.email}`}</output>
      {s.verifyEmail && <button onClick={() => void s.verifyEmail?.()}>Verify account email</button>}
      {s.openEmailVerification && <button onClick={s.openEmailVerification}>Open email verification</button>}
      {s.addPassword && <button onClick={s.addPassword}>Open password setup</button>}
      {s.signOut && <button onClick={() => void s.signOut?.()}>Sign out</button>}
    </div>
  );
}

/** Renders the gate with the server's config already loaded (or `null` to leave it to the server). */
function renderGate(cfg: ConfigOut | null) {
  const queryClient = newQueryClient();
  if (cfg) queryClient.setQueryData(keys.config, cfg);
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <Inside />
      </AuthProvider>
    </QueryClientProvider>,
  );
  return { user, queryClient };
}

function fakeUser(uid: string, email: string | null): FakeUser {
  return {
    uid,
    email,
    displayName: "Pat Analyst",
    getIdToken: vi.fn<(forceRefresh?: boolean) => Promise<string>>(() => Promise.resolve(`token-${uid}`)),
    emailVerified: true,
    providerData: [{ providerId: "google.com" }],
  };
}

/** Firebase reports who is signed in (or null), as onAuthStateChanged does after it starts. */
async function firebaseSays(u: FakeUser | null) {
  await vi.waitFor(() => expect(fb.listener, "the provider subscribed to Firebase's auth state").not.toBeNull());
  fb.auth.currentUser = u;
  act(() => fb.listener?.(u));
}

beforeEach(() => {
  fb.listener = null;
  fb.onError = null;
  fb.auth.currentUser = null;
  fb.popup.mockReset().mockResolvedValue();
  fb.signOut.mockReset().mockResolvedValue();
  fb.initialized.mockReset();
  fb.link.mockReset().mockResolvedValue();
  fb.signInEmail.mockReset();
  fb.createEmail.mockReset();
  fb.verify.mockReset().mockResolvedValue();
  fb.reset.mockReset().mockResolvedValue();
  fb.reload.mockReset();
  fb.reauthenticate.mockReset();
});
afterEach(() => vi.unstubAllGlobals());

/** Publish `cfg` in the page, as the static host does for the hosted app. */
function publishConfig(cfg: ConfigOut) {
  const script = document.createElement("script");
  script.type = "application/json";
  script.id = "boot-config";
  script.textContent = JSON.stringify(cfg);
  document.head.append(script);
}

describe("while the backend wakes up", () => {
  /** Answers held until the test releases them, as a cold backend does. */
  let release: (r: Response) => void;
  const answer = (response: Response) =>
    act(() => {
      release(response);
      return Promise.resolve();
    });
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.stubGlobal(
      "fetch",
      vi.fn(
        () =>
          new Promise<Response>((resolve) => {
            release = resolve;
          }),
      ),
    );
  });
  afterEach(() => {
    vi.useRealTimers();
    document.querySelector("#boot-config")?.remove();
  });
  const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

  it("explains a long wait, but not a short one", async () => {
    renderGate(null);
    expect(screen.queryByText(/Waking up/), "an ordinary start says nothing about waking").toBeNull();
    await wait(2000);
    expect(screen.getByRole("status").textContent).toContain("Waking up Persona Score");
    expect(screen.getByText(/goes to sleep when nobody is using it/)).toBeTruthy();
  });

  it("keeps waiting through gateway timeouts and opens once the backend answers", async () => {
    renderGate(null);
    await wait(2000);
    await answer(new Response("<html>timeout</html>", { status: 504 }));
    await wait(3000);
    expect(screen.queryByRole("alert"), "a gateway timeout is part of waking").toBeNull();
    await answer(Response.json(config("dev@example.com")));
    expect((await screen.findByLabelText("Signed in as")).textContent).toBe("dev:dev@example.com");
  });

  it("stops waiting after three minutes and offers a retry", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response("", { status: 503 }))),
    );
    renderGate(null);
    await wait(190_000);
    expect(screen.getByRole("alert").textContent).toContain("Persona Score could not start");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("offers sign-in from the published settings before the backend answers", async () => {
    publishConfig({ ...config(null), auth_mode: "firebase" });
    renderGate(null);
    await firebaseSays(null);
    await wait(2000);
    expect(screen.getByRole("button", { name: /Google/ })).toBeTruthy();
    // Signed in, but the app itself waits for the server's own settings.
    act(() => fb.listener?.(fakeUser("u1", "pat@example.com")));
    expect(screen.queryByLabelText("Signed in as")).toBeNull();
    expect(screen.getByRole("status").textContent).toContain("Waking up Persona Score");
    await answer(Response.json({ ...config(null), auth_mode: "firebase" }));
    await firebaseSays(fakeUser("u1", "pat@example.com"));
    expect((await screen.findByLabelText("Signed in as")).textContent).toBe("firebase:pat@example.com");
  });

  it("lets the server's delegated session replace the published settings", async () => {
    publishConfig({ ...config(null), auth_mode: "firebase" });
    renderGate(null);
    await firebaseSays(null);
    await answer(Response.json({ ...config(null), auth_mode: "firebase", agent_session: true }));
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledTimes(2));
    await answer(Response.json({ user_id: "agent_1", name: "Test client", workspaces: [] }));
    expect((await screen.findByLabelText("Signed in as")).textContent).toBe("agent:Agent · Test client");
  });

  it("ignores unusable published settings", async () => {
    publishConfig({ ...config("dev@example.com"), auth_mode: "firebase" });
    document.querySelector("#boot-config")!.textContent = "not json";
    renderGate(null);
    await wait(2000);
    expect(fb.initialized).not.toHaveBeenCalled();
    expect(screen.getByRole("status").textContent).toContain("Waking up");
  });
});

describe("AuthProvider", () => {
  it("opens a delegated browser session without loading Firebase", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(Response.json({ user_id: "agent_1", name: "Test client", workspaces: [] })),
    );
    renderGate({ ...config(null), agent_session: true });
    expect((await screen.findByLabelText("Signed in as")).textContent).toBe("agent:Agent · Test client");
    expect(fb.initialized).not.toHaveBeenCalled();
  });

  it("ends a delegated browser session on revocation without offering password setup", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(Response.json({ user_id: "agent_1", name: "Test client", workspaces: [] })),
    );
    renderGate({ ...config(null), agent_session: true });
    await screen.findByLabelText("Signed in as");
    act(() => reportUnauthorized());
    expect((await screen.findByText("Agent browser session ended")).textContent).toBe("Agent browser session ended");
    expect(screen.queryByRole("button", { name: "Open password setup" })).toBeNull();
  });

  it("offers email and password alongside both social providers", async () => {
    renderGate(config(null));
    await firebaseSays(null);
    expect(screen.getByRole("button", { name: "Sign in with email" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Continue with Google" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Continue with Microsoft" })).toBeTruthy();
  });

  it("keeps keyboard focus in the email form when opening it or changing modes", async () => {
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    screen.getByRole("button", { name: "Sign in with email" }).focus();
    await user.keyboard("{Enter}");
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Email" }));
    screen.getByRole("button", { name: "Forgot password" }).focus();
    await user.keyboard("{Enter}");
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Email" }));
    screen.getByRole("button", { name: "Back to sign in" }).focus();
    await user.keyboard("{Enter}");
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Email" }));
  });

  it("finishes a Microsoft link only after signing into the verified password account", async () => {
    const pat = fakeUser("u1", "pat@example.com");
    pat.providerData = [{ providerId: "password" }];
    fb.popup.mockRejectedValueOnce({
      code: "auth/account-exists-with-different-credential",
      customData: { email: pat.email },
    });
    fb.signInEmail.mockImplementationOnce(() => {
      fb.auth.currentUser = pat;
      return Promise.resolve({ user: pat });
    });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Continue with Microsoft" }));
    await screen.findByRole("alert");
    await user.click(screen.getByRole("button", { name: "Sign in with email" }));
    await user.type(screen.getByRole("textbox", { name: "Email" }), "pat@example.com");
    await user.type(screen.getByLabelText("Password"), "a long unique password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await vi.waitFor(() =>
      expect(
        fb.link,
        "an OAuth credential can be attached after proving control of the verified account",
      ).toHaveBeenCalledWith(pat, fb.pendingCredential),
    );
  });

  it("sends a signup verification email through Firebase", async () => {
    const pat = fakeUser("u1", "pat@example.com");
    fb.createEmail.mockResolvedValue({ user: pat });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Sign in with email" }));
    await user.click(screen.getByRole("button", { name: "Create account" }));
    await user.type(screen.getByRole("textbox", { name: "Email" }), "pat@example.com");
    await user.type(screen.getByLabelText("Password"), "a long unique password");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    await vi.waitFor(() =>
      expect(fb.verify, "the newly created account gets the verification link").toHaveBeenCalledWith(pat, {
        url: window.location.href,
      }),
    );
  });

  it("asks for a longer password before attempting registration", async () => {
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Sign in with email" }));
    await user.click(screen.getByRole("button", { name: "Create account" }));
    await user.type(screen.getByRole("textbox", { name: "Email" }), "pat@example.com");
    await user.type(screen.getByLabelText("Password"), "short");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect((await screen.findByRole("alert")).textContent).toContain("at least 15 characters");
    expect(fb.createEmail).not.toHaveBeenCalled();
  });

  it("lets a Microsoft user verify their email and unlock password setup from the account menu", async () => {
    const pat = fakeUser("u1", "pat@example.com");
    pat.emailVerified = false;
    pat.providerData = [{ providerId: "microsoft.com" }];
    fb.reload.mockImplementation(() => {
      pat.emailVerified = true;
    });
    const { user } = renderGate(config(null));
    await firebaseSays(pat);
    await user.click(screen.getByRole("button", { name: "Open email verification" }));
    expect(screen.getByRole("dialog", { name: "Verify your email" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Send verification email" }));
    expect((await screen.findByRole("status")).textContent).toBe("Verification email sent.");
    await user.click(screen.getByRole("button", { name: "I've verified my email" }));
    expect(await screen.findByRole("button", { name: "Open password setup" })).toBeTruthy();
    expect(screen.queryByRole("dialog", { name: "Verify your email" })).toBeNull();
  });

  it("permits an unverified Microsoft account to request verification before adding a password", async () => {
    const pat = fakeUser("u1", "pat@example.com");
    pat.emailVerified = false;
    pat.providerData = [{ providerId: "microsoft.com" }];
    const { user } = renderGate(config(null));
    await firebaseSays(pat);
    await user.click(screen.getByRole("button", { name: "Verify account email" }));
    await vi.waitFor(() => expect(fb.verify).toHaveBeenCalledWith(pat, { url: window.location.href }));
    expect(screen.queryByRole("button", { name: "Open password setup" })).toBeNull();
  });

  it("does not disclose whether a reset address has an account", async () => {
    fb.reset.mockRejectedValue({ code: "auth/user-not-found" });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Sign in with email" }));
    await user.click(screen.getByRole("button", { name: "Forgot password" }));
    await user.type(screen.getByRole("textbox", { name: "Email" }), "unknown@example.com");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(
      (await screen.findByRole("status")).textContent,
      "unknown addresses get the generic success message",
    ).toContain("If this address can receive a password reset");
  });

  it.each([
    ["auth/invalid-credential", "Email or password is incorrect."],
    ["auth/too-many-requests", "Too many attempts. Wait a while and try again."],
    ["auth/network-request-failed", "Email sign-in is unavailable right now. Try again later."],
  ])("shows safe feedback for %s", async (code, message) => {
    fb.signInEmail.mockRejectedValue({ code });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Sign in with email" }));
    await user.type(screen.getByRole("textbox", { name: "Email" }), "pat@example.com");
    await user.type(screen.getByLabelText("Password"), "a long unique password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect((await screen.findByRole("alert")).textContent, "failed sign-in should show safe feedback").toBe(message);
  });

  it("clears credentials and reset feedback when returning to sign in", async () => {
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Sign in with email" }));
    await user.type(screen.getByRole("textbox", { name: "Email" }), "pat@example.com");
    await user.type(screen.getByLabelText("Password"), "a long unique password");
    await user.click(screen.getByRole("button", { name: "Forgot password" }));
    await user.click(screen.getByRole("button", { name: "Send reset link" }));
    expect((await screen.findByRole("status")).textContent).toContain("If this address can receive");
    await user.click(screen.getByRole("button", { name: "Back to sign in" }));
    expect(screen.queryByRole("status"), "reset feedback belongs to the reset form").toBeNull();
    expect(screen.getByLabelText<HTMLInputElement>("Password").value, "return with a blank password").toBe("");
  });

  it("uses the same signed-in account to resend verification", async () => {
    const pat = fakeUser("u1", "pat@example.com");
    pat.emailVerified = false;
    pat.providerData = [{ providerId: "password" }];
    const { user } = renderGate(config(null));
    await firebaseSays(pat);
    await user.click(screen.getByRole("button", { name: "Resend verification email" }));
    expect((await screen.findByRole("status")).textContent).toBe("Verification email sent.");
    expect(fb.verify, "resend must use the current account").toHaveBeenCalledWith(pat, { url: window.location.href });
  });

  it("keeps the verification gate visible when refreshing the account fails", async () => {
    const pat = fakeUser("u1", "pat@example.com");
    pat.emailVerified = false;
    pat.providerData = [{ providerId: "password" }];
    fb.reload.mockImplementation(() => {
      throw new Error("offline");
    });
    const { user } = renderGate(config(null));
    await firebaseSays(pat);
    await user.click(screen.getByRole("button", { name: "I've verified my email" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Could not check verification. Try again.");
    expect(screen.queryByLabelText("Signed in as"), "the API token was not refreshed").toBeNull();
  });

  it("refreshes the token before letting a verified password user into the app", async () => {
    const pat = fakeUser("u1", "pat@example.com");
    pat.emailVerified = false;
    pat.providerData = [{ providerId: "password" }];
    fb.reload.mockImplementation(() => {
      pat.emailVerified = true;
    });
    const { user } = renderGate(config(null));
    await firebaseSays(pat);
    expect(screen.queryByLabelText("Signed in as"), "the unverified user cannot see the app").toBeNull();
    await user.click(screen.getByRole("button", { name: "I've verified my email" }));
    expect((await screen.findByLabelText("Signed in as")).textContent).toContain("firebase:pat@example.com");
    expect(pat.getIdToken, "the API needs a fresh token carrying email_verified").toHaveBeenCalledWith(true);
  });

  it("links a password to the same account only after fresh reauthentication", async () => {
    const pat = fakeUser("u1", "pat@example.com");
    fb.reauthenticate.mockResolvedValue({ user: pat });
    const { user } = renderGate(config(null));
    await firebaseSays(pat);
    await user.click(screen.getByRole("button", { name: "Open password setup" }));
    await user.type(screen.getByLabelText("New password"), "a long unique password");
    await user.click(screen.getByRole("button", { name: "Add password" }));
    expect((await screen.findByRole("status")).textContent).toContain("Password added for pat@example.com");
    expect(fb.reauthenticate, "the current account must authenticate again").toHaveBeenCalledWith(
      pat,
      expect.objectContaining({
        providerId: "google.com",
      }),
    );
    expect(fb.link, "the credential is attached to the current Firebase user").toHaveBeenCalledWith(pat, {
      email: "pat@example.com",
      password: "a long unique password",
    });
  });

  it("discards a cancelled password draft without asking Firebase to link it", async () => {
    const { user } = renderGate(config(null));
    await firebaseSays(fakeUser("u1", "pat@example.com"));
    await user.click(screen.getByRole("button", { name: "Open password setup" }));
    await user.type(screen.getByLabelText("New password"), "short");
    await user.click(screen.getByRole("button", { name: "Add password" }));
    expect((await screen.findByRole("alert")).textContent).toContain("at least 15 characters");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog", { name: "Add password" })).toBeNull();
    expect(fb.reauthenticate).not.toHaveBeenCalled();
  });

  it("does not link a password when the popup returns a different account", async () => {
    fb.reauthenticate.mockResolvedValue({ user: fakeUser("u2", "sam@example.com") });
    const { user } = renderGate(config(null));
    await firebaseSays(fakeUser("u1", "pat@example.com"));
    await user.click(screen.getByRole("button", { name: "Open password setup" }));
    await user.type(screen.getByLabelText("New password"), "a long unique password");
    await user.click(screen.getByRole("button", { name: "Add password" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Confirm the same account");
    expect(fb.link, "the selected account does not match the signed-in UID").not.toHaveBeenCalled();
  });

  it("lets everyone in as the fixed local user when the server runs without sign-in", () => {
    renderGate(config("analyst@example.com"));
    expect(screen.getByLabelText("Signed in as").textContent, "the session is the server's local user").toBe(
      "dev:analyst@example.com",
    );
    expect(screen.queryByRole("button", { name: "Sign out" }), "a local user cannot sign out").toBeNull();
  });

  it("shows the sign-in page, not the app, to someone who is not signed in", async () => {
    renderGate(config(null));
    expect(screen.getByRole("status").textContent, "the gate waits for Firebase before deciding").toBe(
      "Checking your session…",
    );
    await firebaseSays(null);
    expect(
      screen.getByRole("button", { name: "Continue with Google" }),
      "a signed-out visitor is asked to sign in",
    ).toBeTruthy();
    expect(screen.queryByLabelText("Signed in as"), "nothing of the app shows before sign-in").toBeNull();
  });

  it("opens the app for a signed-in user and signs requests with their token", async () => {
    renderGate(config(null));
    await firebaseSays(fakeUser("u1", "pat@example.com"));
    expect(screen.getByLabelText("Signed in as").textContent, "the session is the Firebase user").toBe(
      "firebase:pat@example.com",
    );
    expect(
      fb.initialized,
      "the API's snake_case config reaches the SDK under its camelCase names",
    ).toHaveBeenCalledWith(
      { apiKey: "test", authDomain: "test.invalid", projectId: "test", appId: "test" }, // pragma: allowlist secret
    );
    expect(await authHeaders(), "requests carry the signed-in user's ID token").toEqual({
      Authorization: "Bearer token-u1",
    });
  });

  it("signs the user out when the server rejects their sign-in", async () => {
    // A 401 means the server no longer accepts this token (revoked, or from the wrong project). Staying "signed in"
    // would leave every request failing; signing out shows the sign-in page instead.
    renderGate(config(null));
    await firebaseSays(fakeUser("u1", "pat@example.com"));
    act(() => reportUnauthorized());
    await vi.waitFor(() => expect(fb.signOut, "a rejected sign-in signs the user out of Firebase").toHaveBeenCalled());
  });

  it("names a user without an email by their display name", async () => {
    renderGate(config(null));
    await firebaseSays(fakeUser("u1", null));
    expect(screen.getByLabelText("Signed in as").textContent, "the display name stands in for the email").toBe(
      "firebase:Pat Analyst",
    );
  });

  it("explains a blocked sign-in window in plain words", async () => {
    fb.popup.mockRejectedValue({ code: "auth/popup-blocked" });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Continue with Google" }));
    expect((await screen.findByRole("alert")).textContent, "the person is told how to allow the window").toMatch(
      /blocked the sign-in window/,
    );
  });

  it("says nothing when the person closes the sign-in window themselves", async () => {
    fb.popup.mockRejectedValue({ code: "auth/popup-closed-by-user" });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Continue with Google" }));
    await vi.waitFor(() => expect(fb.popup, "the popup was opened").toHaveBeenCalled());
    expect(screen.queryByRole("alert"), "closing the window on purpose is not an error").toBeNull();
  });

  it.each([
    ["auth/network-request-failed", /Could not reach Google/],
    ["auth/unauthorized-domain", /not enabled for this address/],
    ["auth/internal-error", /did not complete \(auth\/internal-error\)/],
  ])("reports the sign-in failure %s in words the person can act on", async (code, text) => {
    fb.popup.mockRejectedValue({ code });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Continue with Google" }));
    expect((await screen.findByRole("alert")).textContent, `${code} is explained in plain words`).toMatch(text);
  });

  it("signs in through Microsoft with the microsoft.com provider, asking which account to use", async () => {
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Continue with Microsoft" }));
    await vi.waitFor(() => expect(fb.popup, "the Microsoft button opens a sign-in popup").toHaveBeenCalledTimes(1));
    expect(fb.popup.mock.calls[0]?.[0], "the popup is for Microsoft, with the account picker shown").toMatchObject({
      providerId: "microsoft.com",
      params: { prompt: "select_account" },
    });
  });

  it("adds Microsoft to an existing Google account once the person continues with Google", async () => {
    // Firebase keeps one account per email, so a Google user who tries Microsoft with the same address is refused
    // with the Microsoft credential attached. Signing in with Google proves they own the account; the credential
    // is then linked, so either button works from now on.
    const pat = fakeUser("u1", "pat@example.com");
    fb.popup
      .mockRejectedValueOnce({
        code: "auth/account-exists-with-different-credential",
        customData: { email: "pat@example.com" },
      })
      .mockImplementationOnce(() => {
        fb.auth.currentUser = pat;
        return Promise.resolve({ user: pat });
      });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Continue with Microsoft" }));
    expect(
      (await screen.findByRole("alert")).textContent,
      "collision feedback does not disclose a sign-in method",
    ).toMatch(/Sign in using your existing method/);
    await user.click(screen.getByRole("button", { name: "Continue with Google" }));
    await vi.waitFor(() =>
      expect(fb.link, "the Microsoft credential is linked to the Google account").toHaveBeenCalledWith(
        pat,
        fb.pendingCredential,
      ),
    );
  });

  it("does not link the pending Microsoft sign-in to an account with a different email", async () => {
    // Whoever is at the keyboard may pick another Google account in the popup; linking then would join two people.
    fb.popup
      .mockRejectedValueOnce({
        code: "auth/account-exists-with-different-credential",
        customData: { email: "pat@example.com" },
      })
      .mockResolvedValueOnce({ user: fakeUser("u2", "sam@example.com") });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Continue with Microsoft" }));
    await user.click(await screen.findByRole("button", { name: "Continue with Google" }));
    await vi.waitFor(() => expect(fb.popup, "both sign-in windows were opened").toHaveBeenCalledTimes(2));
    expect(fb.link, "a different account is signed in but never linked").not.toHaveBeenCalled();
  });

  it("names Microsoft, not Google, when Microsoft cannot be reached", async () => {
    fb.popup.mockRejectedValue({ code: "auth/network-request-failed" });
    const { user } = renderGate(config(null));
    await firebaseSays(null);
    await user.click(screen.getByRole("button", { name: "Continue with Microsoft" }));
    expect((await screen.findByRole("alert")).textContent, "the message names the provider that was tried").toMatch(
      /Could not reach Microsoft/,
    );
  });

  it("forgets the signed-in user's cached data on sign-out, keeping only the server's config", async () => {
    const { user, queryClient } = renderGate(config(null));
    await firebaseSays(fakeUser("u1", "pat@example.com"));
    queryClient.setQueryData(keys.me, { user_id: "u1" });
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(fb.signOut, "Firebase was asked to sign out").toHaveBeenCalled();
    await vi.waitFor(() =>
      expect(queryClient.getQueryData(keys.me), "the account's data was dropped from the cache").toBeUndefined(),
    );
    expect(queryClient.getQueryData(keys.config), "the server's config stays").toBeTruthy();
  });

  it("never shows one account's cached data to the next account that signs in", async () => {
    const { queryClient } = renderGate(config(null));
    await firebaseSays(fakeUser("u1", "pat@example.com"));
    queryClient.setQueryData(keys.projects("workspace_of_u1"), [{ id: "proj_of_u1" }]);
    await firebaseSays(fakeUser("u2", "sam@example.com"));
    expect(screen.getByLabelText("Signed in as").textContent, "the second account is signed in").toBe(
      "firebase:sam@example.com",
    );
    expect(
      queryClient.getQueryData(keys.projects("workspace_of_u1")),
      "the first account's projects were dropped",
    ).toBeUndefined();
  });

  it("says sign-in could not be set up when Firebase fails to start", async () => {
    renderGate(config(null));
    await vi.waitFor(() => expect(fb.onError, "the provider subscribed to Firebase's errors").not.toBeNull());
    act(() => fb.onError?.(new Error("bad api key")));
    expect(
      screen.getByText("Sign-in could not be set up"),
      "a broken sign-in is reported, not left spinning",
    ).toBeTruthy();
  });

  it("says the app could not start when the server's config cannot be loaded", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof fetch>().mockRejectedValue(new TypeError("offline")));
    renderGate(null);
    expect(
      await screen.findByText("Persona Score could not start"),
      "a server that cannot be reached is reported, not left spinning",
    ).toBeTruthy();
  });

  it("refuses to give a session to a screen outside the provider", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => renderHook(() => useSession()), "useSession outside AuthProvider is a programming error").toThrow(
      /inside AuthProvider/,
    );
  });
});

it("shows the operator's password sign-in without starting Firebase", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ detail: "Sign in" }, { status: 401 })));
  renderGate({ ...config(null), auth_mode: "password" });
  expect(await screen.findByLabelText("Password")).toBeTruthy();
  expect(fb.initialized).not.toHaveBeenCalled();
});

it("reports a local session lookup outage before asking for a password", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ detail: "Offline" }, { status: 503 })));
  renderGate({ ...config(null), auth_mode: "password" });
  expect(await screen.findByText("Session unavailable")).toBeTruthy();
});

it("clears a rejected local password and lets the operator retry", async () => {
  const fetch = vi
    .fn<typeof globalThis.fetch>()
    .mockImplementation(() => Promise.resolve(Response.json({}, { status: 401 })));
  vi.stubGlobal("fetch", fetch);
  const { user } = renderGate({ ...config(null), auth_mode: "password" });
  const password = await screen.findByLabelText("Password");
  await user.type(screen.getByLabelText("Email"), "user@example.test");
  await user.type(password, "example passphrase");
  await user.click(screen.getByRole("button", { name: /^Sign in$/ }));
  expect(await screen.findByText("Email or password is incorrect.")).toBeTruthy();
  expect((password as HTMLInputElement).value).toBe("");
  expect(fetch).toHaveBeenCalledWith("/api/auth/login", expect.objectContaining({ method: "POST" }));
});

it("offers the installation identity provider on the OIDC sign-in page", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({}, { status: 401 })));
  renderGate({ ...config(null), auth_mode: "oidc" });
  expect(await screen.findByRole("button", { name: "Sign in with your identity provider" })).toBeTruthy();
  expect(screen.queryByLabelText("Password")).toBeNull();
});

it("opens the workspace for an existing installation session", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(Response.json({ user_id: "local:test", email: "user@example.test" })),
  );
  renderGate({ ...config(null), auth_mode: "password" });
  expect((await screen.findByLabelText("Signed in as")).textContent).toBe("installation:user@example.test");
  expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
});
