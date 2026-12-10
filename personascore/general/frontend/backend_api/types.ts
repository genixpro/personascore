/**
 * The API's data shapes. Everything comes from schema.gen.ts, which is generated from the backend's OpenAPI spec
 * (`pscore generate api-types`). The app imports API shapes from this one module, never from the generated file, so
 * a name the app wants for itself can be added here later without touching every import. Do not hand-write
 * response shapes here.
 */
export type * from "./schema.gen";
