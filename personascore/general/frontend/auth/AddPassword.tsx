/** Add a second sign-in method without creating a second Persona Score account. */
import { useRef, useState } from "react";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Form, TextField } from "@/general/frontend/ui/forms/fields";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Drawer } from "@/general/frontend/ui/overlays/Drawer";
import { hasMinimumPasswordLength } from "./password";

/** The password stays in the form until the user reauthenticates and Firebase accepts the link. */
export function AddPassword({
  email,
  provider,
  onAdd,
  onClose,
}: {
  /** The existing verified email, fixed for this operation. */
  email: string;
  provider: string;
  onAdd: (password: string) => Promise<void>;
  onClose: () => void;
}) {
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState("");
  // Prevent two submissions from opening competing reauthentication windows.
  const running = useRef(false);
  async function submit() {
    if (running.current || saved) return;
    if (!hasMinimumPasswordLength(password)) {
      setError("Choose a password with at least 15 characters.");
      return;
    }
    // Keep the drawer open and keep the form out of a second popup until Firebase responds.
    running.current = true;
    setPending(true);
    setError("");
    // Retain the draft after a cancelled popup so the user can retry.
    try {
      await onAdd(password);
      // Clear the credential once it has been accepted.
      setSaved(true);
      setPassword("");
    } catch {
      // Reauthenticate with the original account after a cancellation or account mismatch.
      setError(`Could not add the password. Confirm the same account in the ${provider} window and try again.`);
    } finally {
      setPending(false);
      running.current = false;
    }
  }
  return (
    <Drawer
      isOpen
      onOpenChange={(open) => {
        if (!open && !pending) onClose();
      }}
      aria-label="Add password"
    >
      <Panel padding="lg">
        <h2 className="t-heading" data-size="md">
          Add password
        </h2>
        {saved ? (
          <>
            <p role="status">Password added for {email}.</p>
            <Button variant="sec" onPress={onClose}>
              Done
            </Button>
          </>
        ) : (
          <Form
            onSubmit={(event) => {
              event.preventDefault();
              void submit();
            }}
          >
            <p>
              Confirm your {provider} sign-in to add a password for {email}.
            </p>
            <TextField label="Email" type="email" autoComplete="username" value={email} isReadOnly />
            <TextField
              label="New password"
              type="password"
              autoComplete="new-password"
              description="Use at least 15 characters."
              value={password}
              onChange={setPassword}
              isRequired
              isDisabled={pending}
            />
            {error && (
              <p className="form-error" role="alert">
                {error}
              </p>
            )}
            <div className="form-actions">
              <Button variant="pri" type="submit" isPending={pending}>
                Add password
              </Button>
              <Button variant="sec" isDisabled={pending} onPress={onClose}>
                Cancel
              </Button>
            </div>
          </Form>
        )}
      </Panel>
    </Drawer>
  );
}
