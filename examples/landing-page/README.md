# Reviewing a warehouse handover page

Read the [one-page product](index.html) and the [buyer persona](persona.yaml). The buyer wants the next shift to know about an unresolved issue. The [scorecard](card.yaml) captures that perspective in its description. The standalone scoring command takes this scorecard and the page as inputs.

Open the [saved report](report.json). The page names the supervisor and gives an example of an issue assigned to the incoming shift. It leaves the supervisor’s question about working offline unanswered. The two weighted totals are 62.5 and 63.5, giving a mean of 63. The two totals show repeat variation for this example. They do not measure real buyer reactions.

The report was produced by the local HTML capture and grading pipeline using two authored responses. The model label is `offline-fixture`. Provider spend for producing this example was $0. Live output and pricing depend on the selected model and your provider account.

After installing, generate an unmodified rubric without cloud credentials:

```sh
./pscore scorecard template --out /tmp/first-impression.yaml
```

To grade the example live with a fresh local installation, set one of `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GEMINI_API_KEY` in the checkout’s `.env`. Run `./pscore doctor` to check the grading role. See the [model access guide](../../docs/operations/self-hosting.md#choose-model-access) for other provider configurations.

Run from the repository root:

```sh
./pscore score run --html examples/landing-page/index.html --scorecard-file examples/landing-page/card.yaml --out /tmp/shift-note-live.json
```

This last command sends the captured page and rubric to the provider and incurs usage charges. Use a new output path for each run to retain the results.
