# Third-party materials

The MIT license covers Bradley Arsenault’s original Persona Score software and accompanying original documentation. Separately authored works retain their respective licenses. Website content captured by a user, provider search results, customer records and third-party quotations are outside that grant. The official name and artwork are covered by the [brand policy](TRADEMARKS.md).

## Web application

Bricolage Grotesque and DM Sans include their copyright statements and SIL Open Font License texts beside the bundled WOFF2 files in `personascore/general/frontend/public/fonts/`. The build also uses the Fontsource distributions of Hanken Grotesk, IBM Plex Mono and Source Serif 4. Their upstream notices accompany the fonts in the web distribution. The build generates `third-party-licenses.md` from the packages bundled into its JavaScript.

The OpenAI, Claude and Google Gemini marks beside grading models use path data from Simple Icons 13.21.0, released under CC0-1.0. The marks are trademarks of OpenAI, Anthropic and Google. They identify the maker of a model and imply no endorsement.

## Python, Node and containers

The backend and CLI lock their Python dependency graphs separately. The web application uses the root pnpm lockfile and the optional Firebase auth hook uses its own npm lockfile. Installed Python distributions retain their upstream license and metadata directories. Redistributors should keep the notices accompanying the artifacts they ship. The Dockerfile uses Python and Node base images, Debian packages, and Playwright Chromium. Their individual licenses apply to redistributed images.

The PostgreSQL adapter uses the Psycopg driver and its binary distribution, both distributed under LGPL-3.0-only. Their wheels include upstream license notices.

The local MongoDB example downloads the Community Server separately. MongoDB publishes its server licensing terms at https://www.mongodb.com/legal/licensing/community-edition. Using cloud services also requires the operator’s own account and applicable service agreements.
