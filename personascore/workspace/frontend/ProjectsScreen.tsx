/**
 * A workspace's projects (`/w/:workspace`): every project the workspace holds, newest first, and the form to
 * start a new one. A project is one product whose personas are researched and whose sites are scored.
 */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type SyntheticEvent } from "react";
import { useNavigate } from "react-router";
import { transientReadFailure, api, errorMessage, keys } from "@/general/frontend/backend_api/client";
import { Cell, Column, Row, Table, TableBody, TableHeader } from "@/general/frontend/ui/collections/Table";
import { Button } from "@/general/frontend/ui/controls/Button";
import { formatDate } from "@/general/frontend/ui/display/format";
import { Form, TextArea, TextField } from "@/general/frontend/ui/forms/fields";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Empty, ErrorState, RefreshNotice, Loading } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { projectHref } from "./links";

/** The projects table and the "New project" button, which opens the form above the list. */
export function ProjectsScreen() {
  // The route always has `:workspace`; the default only satisfies the type, and an empty id would be refused by the API.
  const { workspace = "" } = useAddressParams();
  return <ProjectList key={workspace} workspace={workspace} />;
}

/** The creation draft belongs to the workspace for which it was opened. */
function ProjectList({ workspace }: { workspace: string }) {
  const query = useQuery({ queryKey: keys.projects(workspace), queryFn: () => api.projects(workspace) });
  const [formOpen, setFormOpen] = useState(false);
  const newProjectRef = useRef<HTMLButtonElement>(null);
  // Cancelling hands focus back to the button that opened the form.
  const cancel = () => {
    setFormOpen(false);
    // Wait a frame: the button is only rendered again once the form has closed, so focusing now would find no node.
    requestAnimationFrame(() => newProjectRef.current?.focus());
  };

  return (
    <Page>
      <ScreenHeader
        title="Projects"
        explain="One project per product: its personas, their research, and how they score your site."
        primary={
          !formOpen && (
            <Button ref={newProjectRef} variant="pri" onPress={() => setFormOpen(true)}>
              New project
            </Button>
          )
        }
      />

      {formOpen && <NewProjectForm workspace={workspace} onCancel={cancel} />}

      <RefreshNotice query={query} />
      {query.isPending ? (
        <Loading layout="list" label="Loading projects" />
      ) : !query.data || (query.error && !transientReadFailure(query.error)) ? (
        <ErrorState title="Projects could not be loaded" error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.length === 0 ? (
        <Empty title="No projects yet">Create a project for the product you want to research.</Empty>
      ) : (
        <div className="table-wrap">
          <Table aria-label="Projects">
            <TableHeader>
              <Column isRowHeader>Project</Column>
              <Column>Product URL</Column>
              <Column>Created</Column>
            </TableHeader>
            <TableBody items={query.data}>
              {(p) => (
                // textValue: the row's children are markup, so React Aria needs plain text for type-ahead and its
                // accessible label.
                <Row id={p.id} href={projectHref(p.url_segment ?? p.id)} textValue={p.name}>
                  <Cell>
                    <span className="row-link">{p.name}</span>
                  </Cell>
                  {/* Plain text, not a link: the whole row already opens the project, and a link inside it would
                      send a click meant for the row to another site. */}
                  <Cell>{p.product.url ?? <Text tone="faint">Not set</Text>}</Cell>
                  <Cell>{formatDate(p.created_at)}</Cell>
                </Row>
              )}
            </TableBody>
          </Table>
        </div>
      )}
    </Page>
  );
}

/** A short form for a new project. Only the name is required, and it says so beside itself when left empty. */
function NewProjectForm({ workspace, onCancel }: { workspace: string; onCancel: () => void }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");

  const create = useMutation({
    mutationFn: () =>
      api.createProject(workspace, {
        name: name.trim(),
        // An address left empty is sent as null ("no website"), not as an empty string the API would have to refuse.
        product: { url: url.trim() || null, description: description.trim() },
      }),
    onSuccess: (project) => {
      // Seed the project's cache with the response so its overview opens without a loading state.
      queryClient.setQueryData(keys.project(project.id), project);
      void queryClient.invalidateQueries({ queryKey: keys.projects(workspace) });
      void navigate(projectHref(project.url_segment ?? project.id));
    },
  });

  const submit = (e: SyntheticEvent) => {
    e.preventDefault(); // the app handles the submit; the browser must not post and reload the page
    // Enter pressed twice must not create two projects.
    if (!create.isPending) create.mutate();
  };

  return (
    <Panel padding="lg">
      <Form onSubmit={submit} aria-labelledby="new-project-title">
        <Heading level={2} id="new-project-title">
          New project
        </Heading>
        {/* The maxLength caps are this form's own, to keep a pasted page out of a name; the API validates too. */}
        <TextField
          label="Project name"
          value={name}
          onChange={setName}
          placeholder="Acme Analytics"
          isRequired
          maxLength={120}
          autoComplete="off"
          autoFocus
        />
        <TextField
          label="Product URL"
          description="Optional. The website your personas will score."
          // type="url": the browser checks the address is a full one (with https://) before the form submits.
          type="url"
          value={url}
          onChange={setUrl}
          placeholder="https://example.com"
          maxLength={2000}
          autoComplete="off"
        />
        <TextArea
          label="Product description"
          description="Optional. A few sentences on what the product does and who it is for."
          value={description}
          onChange={setDescription}
          maxLength={2000}
        />
        {create.isError && (
          <p className="form-error" role="alert">
            {errorMessage(create.error)}
          </p>
        )}
        <div className="form-actions">
          <Button type="submit" variant="pri" isPending={create.isPending}>
            {create.isPending ? "Creating…" : "Create project"}
          </Button>
          <Button onPress={onCancel} isDisabled={create.isPending}>
            Cancel
          </Button>
        </div>
      </Form>
    </Panel>
  );
}
