/**
 * Sign-in for the web app. Loads `/api/config` first, which says whether the server runs with a fixed local user
 * (`auth_dev_user`, no sign-in) or with Firebase Authentication (Google, Microsoft or email and password). A slow answer
 * is waited out, and Firebase sign-in can begin from settings published in the page (waking.tsx). Until there is
 * a session, AuthProvider renders the boot or sign-in page instead of the app; inside it, useSession gives the
 * signed-in user.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError, api, configureAuth, errorMessage, keys } from "@/general/frontend/backend_api/client";
import type { ConfigOut } from "@/general/frontend/backend_api/types";
import { PRODUCT_NAME } from "@/general/frontend/product";
import { ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { InstallationSignIn } from "./InstallationSignIn";
import { AddPassword } from "./AddPassword";
import { PasswordSignIn } from "./PasswordSignIn";
import { VerifyPasswordEmail } from "./VerifyPasswordEmail";
import { addPassword, emailActionSettings, passwordLinkProvider, popupProvider } from "./password";
import { PROVIDER_NAME, SignInPage, type SignInProvider } from "./SignInPage";
import { publishedConfig, Starting, useSlow, whenAwake } from "./waking";

/** The signed-in user as the app sees it. */
interface Session {
  /** "dev": the backend runs with a fixed local user and no token is sent. */
  mode: "dev" | "firebase" | "agent" | "installation";
  user_id: string;
  /** What to call the user in the app frame: their email, else their display name. */
  email: string;
  /** Null in dev mode, where there is no session to end. */
  signOut: (() => Promise<void>) | null;
  /** Available for a signed-in Firebase user whose mailbox still needs confirmation. */
  verifyEmail: (() => Promise<void>) | null;
  /** Opens verification for a signed-in account before it can add a password. */
  openEmailVerification?: () => void;
  /** Opens password setup for a verified social account. */
  addPassword?: () => void;
}

const SessionContext = createContext<Session | null>(null);

/** The current session. Throws outside AuthProvider, where there is none by construction. */
export function useSession(): Session {
  const s = useContext(SessionContext);
  if (!s) throw new Error("useSession must be used inside AuthProvider");
  return s;
}

// Type-only imports: the Firebase SDK itself is loaded with dynamic import() only when the server asks for it, so dev
// mode (a fixed local user) never downloads it.
type FirebaseAuth = import("firebase/auth").Auth;
type FirebaseUser = import("firebase/auth").User;
type AuthCredential = import("firebase/auth").AuthCredential;

/**
 * An OAuth sign-in Firebase could not attach to an existing account. Keep it only in memory until
 * the user proves control of the existing account by signing in.
 */
interface PendingLink {
  credential: AuthCredential;
  email: string;
  expiresAt: number;
}

/** The email Firebase attaches to an account-exists error, if any. */
function errorEmail(err: unknown): string | null {
  const data = typeof err === "object" && err !== null && "customData" in err ? err.customData : null;
  const email = typeof data === "object" && data !== null && "email" in data ? data.email : null;
  return typeof email === "string" ? email : null;
}

/**
 * Plain-language text for a failed sign-in through `provider`, or null when the person cancelled and there is
 * nothing to say.
 */
function signInErrorText(err: unknown, provider: SignInProvider): string | null {
  // Firebase errors carry a stable `code` ("auth/popup-blocked"); messages are not meant for end users.
  const code = typeof err === "object" && err !== null && "code" in err ? String(err.code) : "";
  if (
    code === "auth/popup-closed-by-user" ||
    code === "auth/cancelled-popup-request" ||
    code === "auth/user-cancelled"
  ) {
    return null; // the person closed the window; nothing to report
  }
  if (code === "auth/popup-blocked") {
    return "Your browser blocked the sign-in window. Allow pop-ups for this site, then try again.";
  }
  if (code === "auth/network-request-failed") {
    return `Could not reach ${PROVIDER_NAME[provider]} to sign in. Check your connection and try again.`;
  }
  if (code === "auth/account-exists-with-different-credential") {
    // Firebase keeps one account per email address, so the same address cannot arrive through a second provider
    // until the accounts are linked. Pointing back to the first way in is the remedy the person can act on now.
    return "Sign in using your existing method to access this account.";
  }
  if (code === "auth/unauthorized-domain") {
    return "Sign-in is not enabled for this address yet. Ask your administrator to add it to the authorised domains.";
  }
  return `Sign-in did not complete${code ? ` (${code})` : ""}. Try again.`;
}

/**
 * Starts Firebase Authentication when the config calls for it, and follows the signed-in user. `user` is undefined
 * until Firebase has said whether someone is signed in (it restores a session from storage asynchronously), then
 * a User or null.
 */
function useFirebase(config: ConfigOut | undefined) {
  const enabled =
    !!config &&
    (!config.auth_mode || config.auth_mode === "firebase") &&
    !config.auth_dev_user &&
    !config.agent_session;
  const [auth, setAuth] = useState<FirebaseAuth | null>(null);
  const [user, setUser] = useState<FirebaseUser | null | undefined>(); // undefined: not known yet
  const [initError, setInitError] = useState<string | null>(null);

  useEffect(() => {
    if (!enabled || !config) return;
    // The SDK loads asynchronously; if the effect is cleaned up meanwhile (StrictMode's double run, or a config
    // change), `cancelled` stops the stale run from setting state or subscribing.
    let cancelled = false;
    let unsubscribe: (() => void) | undefined;
    void (async () => {
      try {
        const [{ initializeApp, getApps, getApp }, authMod] = await Promise.all([
          import("firebase/app"),
          import("firebase/auth"),
        ]);
        if (cancelled) return;
        // initializeApp throws if the default app already exists (the effect running a second time), so reuse it.
        // The API names the settings in its own snake_case; the SDK wants its camelCase option names.
        const { api_key: apiKey, auth_domain: authDomain, project_id: projectId, app_id: appId } = config.firebase;
        const app = getApps().length ? getApp() : initializeApp({ apiKey, authDomain, projectId, appId });
        const a = authMod.getAuth(app);
        setAuth(a);
        // The getter runs before every request; Firebase returns the cached ID token and
        // refreshes it by itself shortly before it expires. A 401 means the server will not accept this
        // session at all (a revoked account, a token from another project), so sign out: the sign-in page
        // replaces an app whose every request would fail.
        configureAuth(
          () => a.currentUser?.getIdToken() ?? Promise.resolve(null),
          () => void authMod.signOut(a),
        );
        unsubscribe = authMod.onAuthStateChanged(
          a,
          (u) => !cancelled && setUser(u),
          (e) => !cancelled && setInitError(e.message),
        );
      } catch (e) {
        if (!cancelled) setInitError(errorMessage(e));
      }
    })();
    // `unsubscribe` is only set once the SDK has loaded; a cleanup that comes first just marks the run cancelled.
    return () => {
      cancelled = true;
      unsubscribe?.();
    };
  }, [enabled, config]);

  return { enabled, auth, user, initError };
}

// Google first: founders and small product teams mostly work in Google Workspace. Both providers must be enabled
// in the Firebase project.
const SIGN_IN_PROVIDERS: readonly SignInProvider[] = ["google", "microsoft"];

/** Gates the app on a session: renders the boot, error or sign-in page until there is one, then the children. */
export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  // The config never changes while the page is open (it is the server's deployment settings), so it is never stale.
  const configQuery = useQuery({
    queryKey: keys.config,
    queryFn: () => whenAwake(api.config),
    staleTime: Infinity,
  });
  // Until the server answers, the settings published in the page can restore or start a Firebase session.
  const [published] = useState(publishedConfig);
  const config = configQuery.data ?? published ?? undefined;
  const slow = useSlow(configQuery.isPending);
  const installation = config?.auth_mode === "password" || config?.auth_mode === "oidc";
  const agent = useQuery({
    queryKey: keys.me,
    queryFn: api.me,
    enabled: installation || config?.agent_session === true,
    retry: false,
  });
  const [agentExpired, setAgentExpired] = useState(false);
  const { enabled: needsFirebase, auth, user, initError } = useFirebase(config);
  // Which provider's pop-up is open, so only that button shows it is waiting.
  const [signingIn, setSigningIn] = useState<SignInProvider | null>(null);
  const [signInError, setSignInError] = useState<string | null>(null);
  // Email and provider pop-ups share one sign-in surface, so only one can be active.
  const [emailBusy, setEmailBusy] = useState(false);
  const [verifiedUser, setVerifiedUser] = useState<FirebaseUser | null>(null);
  const [verificationUser, setVerificationUser] = useState<FirebaseUser | null>(null);
  const [passwordSetup, setPasswordSetup] = useState<{ user: FirebaseUser; provider: SignInProvider } | null>(null);
  const updateEmailBusy = useCallback((busy: boolean) => {
    if (busy) setSignInError(null);
    setEmailBusy(busy);
  }, []);

  useEffect(() => {
    // Re-check the installation cookie on the first rejected request after a password reset or expiry.
    if (installation && !config?.agent_session && agent.data) {
      configureAuth(
        () => Promise.resolve(null),
        () => window.location.reload(),
      );
      return () => configureAuth(() => Promise.resolve(null));
    }
    if (!config?.agent_session) return;
    // Surface a revoked session immediately and clear data cached while it was active.
    configureAuth(
      () => Promise.resolve(null),
      () => {
        setAgentExpired(true);
        queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "config" });
      },
    );
    return () => configureAuth(() => Promise.resolve(null));
  }, [config?.agent_session, installation, agent.data, queryClient]);

  // Never show one account's cached data to another.
  // Only a change away from a known user clears the cache: the first sign-in after load has nothing to clear.
  // The config is kept, since it is the same for everyone and the app cannot start without it.
  const lastUid = useRef<string | null>(null);
  useEffect(() => {
    const uid = user?.uid ?? null;
    if (lastUid.current !== null && lastUid.current !== uid) {
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "config" });
    }
    lastUid.current = uid;
  }, [user, queryClient]);

  // A collision credential is ephemeral and can only follow a sign-in to the matching Firebase account.
  const [pendingLink, setPendingLink] = useState<PendingLink | null>(null);
  const linkPending = useCallback(
    async (signedIn: FirebaseUser) => {
      setPendingLink(null);
      if (
        !pendingLink ||
        pendingLink.expiresAt <= Date.now() ||
        !signedIn.emailVerified ||
        signedIn.email?.toLowerCase() !== pendingLink.email ||
        auth?.currentUser?.uid !== signedIn.uid
      )
        return;
      try {
        const { linkWithCredential } = await import("firebase/auth");
        // The account may switch while the SDK import resolves.
        if (auth.currentUser?.uid === signedIn.uid) await linkWithCredential(signedIn, pendingLink.credential);
      } catch {
        // An expired or already-linked provider does not invalidate the completed sign-in.
      }
    },
    [auth, pendingLink],
  );
  const signIn = useCallback(
    async (provider: SignInProvider) => {
      if (!auth || emailBusy) return;
      setSigningIn(provider);
      setSignInError(null);
      try {
        const { signInWithPopup } = await import("firebase/auth");
        const result = await signInWithPopup(auth, await popupProvider(provider));
        if (result) await linkPending(result.user);
      } catch (e) {
        // Keep the Firebase credential only when it identifies the account involved in the collision.
        const code = typeof e === "object" && e !== null && "code" in e ? String(e.code) : "";
        const email = errorEmail(e)?.toLowerCase();
        if (code === "auth/account-exists-with-different-credential" && email) {
          const { GoogleAuthProvider, OAuthProvider } = await import("firebase/auth");
          const factory = provider === "google" ? GoogleAuthProvider : OAuthProvider;
          const credential = factory.credentialFromError(e as Parameters<typeof factory.credentialFromError>[0]);
          setPendingLink(credential ? { credential, email, expiresAt: Date.now() + 5 * 60_000 } : null);
        }
        setSignInError(signInErrorText(e, provider));
      } finally {
        setSigningIn(null);
      }
    },
    [auth, emailBusy, linkPending],
  );

  // Firebase's sign-out fires onAuthStateChanged with null, which brings back the sign-in page.
  const signOut = useCallback(async () => {
    if (!auth) return;
    setPendingLink(null);
    setPasswordSetup(null);
    setVerificationUser(null);
    setVerifiedUser(null);
    const { signOut: firebaseSignOut } = await import("firebase/auth");
    await firebaseSignOut(auth);
    // Cleared here as well as by the uid effect above, so nothing of this account outlives the sign-out.
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "config" });
  }, [auth, queryClient]);

  const linkProvider = user ? passwordLinkProvider(user) : null;
  const emailVerified = user?.emailVerified === true;
  // Memoised so the context value keeps its identity between renders and consumers re-render only on a change.
  const session = useMemo<Session | null>(() => {
    if (!config) return null;
    // The HttpOnly session supplies /me directly and never initializes Firebase.
    if (config.agent_session && agent.data) {
      return {
        mode: "agent",
        user_id: agent.data.user_id,
        email: `Agent · ${agent.data.name ?? "Connection"}`,
        signOut: async () => {
          const result = await fetch("/api/agent-credentials/browser", { method: "DELETE" });
          if (!result.ok) throw new Error("Could not close the agent browser session.");
          window.location.reload();
        },
        verifyEmail: null,
      };
    }
    // Installation cookies and delegated browser sessions have different scopes and logout routes.
    if (installation && !config.agent_session && agent.data) {
      return {
        mode: "installation",
        user_id: agent.data.user_id,
        email: agent.data.email ?? "Signed in",
        verifyEmail: null,
        signOut: async () => {
          const response = await fetch("/api/auth/logout", { method: "POST" });
          if (!response.ok) throw new Error("Could not sign out.");
          window.location.reload();
        },
      };
    }
    if (config.auth_dev_user && !config.agent_session) {
      return {
        mode: "dev",
        user_id: `dev:${config.auth_dev_user}`,
        email: config.auth_dev_user,
        signOut: null,
        verifyEmail: null,
      };
    }
    if (!user) return null;
    return {
      mode: "firebase",
      user_id: user.uid,
      // Firebase's User.email may be null, so fall back to the display name, then to a generic label.
      email: user.email ?? user.displayName ?? "Signed in",
      signOut,
      verifyEmail:
        user.email && !emailVerified
          ? async () => {
              const { sendEmailVerification } = await import("firebase/auth");
              await sendEmailVerification(user, emailActionSettings());
            }
          : null,
      openEmailVerification: user.email && !emailVerified ? () => setVerificationUser(user) : undefined,
      addPassword: linkProvider ? () => setPasswordSetup({ user, provider: linkProvider }) : undefined,
    };
  }, [agent.data, config, user, signOut, linkProvider, emailVerified, installation]);

  // A visitor known to be signed out can sign in during a long wait. Everything else needs the server's settings,
  // which alone say whether this browser holds a delegated session.
  if (configQuery.isPending && !(slow && needsFirebase && auth && user === null)) return <Starting slow={slow} />;
  if (configQuery.isError) {
    return (
      <div className="boot">
        <ErrorState
          title={`${PRODUCT_NAME} could not start`}
          error={configQuery.error}
          onRetry={() => void configQuery.refetch()}
        />
      </div>
    );
  }
  // The screens below are tried in order: config, Firebase set-up, session check, then sign-in or the app.
  if (needsFirebase && initError) {
    return (
      <div className="boot">
        <ErrorState
          title="Sign-in could not be set up"
          error={new Error(initError)}
          // A reload, not a refetch: the failure is in loading or starting the SDK, which a fresh page retries.
          onRetry={() => window.location.reload()}
        />
      </div>
    );
  }
  if (needsFirebase && user === undefined) {
    return (
      <div className="boot">
        <Loading compact label="Checking your session" />
      </div>
    );
  }
  // Keep delegated session errors in the agent flow instead of falling through to the human sign-in form.
  if (config?.agent_session && agentExpired) {
    return <ErrorState title="Agent browser session ended" error={new Error("Reopen it from the connected client.")} />;
  }
  if (config?.agent_session && agent.isError) {
    return <ErrorState title="Agent browser session unavailable" error={agent.error} />;
  }
  if (config?.agent_session && agent.isPending) return <Loading compact label="Checking the agent session" />;
  // Signed-out visitors can choose a provider or open the email form.
  if (installation && !config?.agent_session && !session) {
    if (agent.isPending) return <Loading compact label="Checking your session" />;
    if (agent.isError && !(agent.error instanceof ApiError && agent.error.status === 401)) {
      return <ErrorState title="Session unavailable" error={agent.error} onRetry={() => void agent.refetch()} />;
    }
    return <InstallationSignIn oidc={config?.auth_mode === "oidc"} />;
  }
  // Firebase supplies its own provider choices after its SDK has reported a signed-out user.
  if (!session) {
    return (
      <SignInPage
        providers={SIGN_IN_PROVIDERS}
        onSignIn={signIn}
        busy={signingIn}
        error={signInError}
        emailBusy={emailBusy}
      >
        {auth && (
          <PasswordSignIn auth={auth} disabled={signingIn !== null} onBusy={updateEmailBusy} onSignedIn={linkPending} />
        )}
      </SignInPage>
    );
  }
  if (
    user &&
    verifiedUser !== user &&
    !emailVerified &&
    user.providerData.some((entry) => entry.providerId === "password")
  ) {
    return <VerifyPasswordEmail user={user} onVerified={() => setVerifiedUser(user)} signOut={signOut} />;
  }
  return (
    <SessionContext.Provider value={session}>
      {children}
      {user && verificationUser === user && (
        <VerifyPasswordEmail
          user={user}
          signOut={signOut}
          onClose={() => setVerificationUser(null)}
          onVerified={() => {
            setVerifiedUser(user);
            setVerificationUser(null);
          }}
        />
      )}
      {auth && passwordSetup && passwordSetup.user === user && user.email && (
        <AddPassword
          email={user.email}
          provider={PROVIDER_NAME[passwordSetup.provider]}
          onClose={() => setPasswordSetup(null)}
          onAdd={(password) => addPassword(auth, user, password)}
        />
      )}
    </SessionContext.Provider>
  );
}
