# Persona Score

Review a landing page through the eyes of a buyer persona. A scorecard defines what matters, the grader records evidence, and repeated grades show the spread. Use the web app with teammates or run the CLI locally on an unpublished HTML page or PDF.

**[View the worked example](examples/landing-page/README.md)** · [CLI guide](docs/design/cli.md) · [Self-hosting](docs/operations/self-hosting.md)

## Try it without a cloud account

Read the example files directly, or install uv and Node 22 or later and run:

```sh
./pscore install
./pscore scorecard template --out /tmp/first-impression.yaml
```

Installation downloads Python dependencies, the web toolchain and the Playwright browser. A Git clone and an extracted source archive both support the CLI. Model-backed research, persona generation and scoring use your own Vertex project, model access and application default credentials. Set GCP_PROJECT in .env before using those commands. Standard scorecard jobs also require OPENAI_API_KEY on the worker and send the captured PDF and rubric to the three judge providers: on demand for a run of a few cards, and through the providers' Batch APIs for a run of GRADING_BATCH_MIN_CARDS (default 6) or more. The example guide describes the data sent and includes a saved report.

## Local web app

Use MongoDB with replica-set support for transactions. For a local Docker setup:

```sh
docker run -d --name personascore-mongo --ulimit nofile=64000:64000 -p 127.0.0.1:27017:27017 mongo:8 --replSet rs0 --bind_ip_all
docker exec personascore-mongo mongosh --eval 'rs.initiate({_id:"rs0",members:[{_id:0,host:"localhost:27017"}]})'
./pscore dev
```

Open the local URL printed by the command. The default is http://localhost:5470. Local development signs in as the configured development identity. Follow the operator guide for authenticated hosting. Use `./pscore dev --port 5600` to choose the web port for one foreground session. The included Claude preview configuration chooses a free port for each checkout.

## Develop

Run `./pscore check` before committing. See [contributing](CONTRIBUTING.md) for patch submission and testing, [security reporting](SECURITY.md) for private reports and [the product overview](docs/design/v1.md) for architecture.

Original core software is licensed under [MIT](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) and [brand usage](TRADEMARKS.md).
