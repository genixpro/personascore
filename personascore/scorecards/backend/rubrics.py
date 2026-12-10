# pyright: strict
"""The fixed rubrics describe observable examples at every point on the calibrated scale."""

from personascore.general.backend.store.scorecards import CALIBRATED_SCORES, Anchor, Criterion


def criterion(key: str, weight: int, question: str, examples: tuple[str, ...]) -> Criterion:
    """Pair one authored example per line with the exact score scale."""
    return Criterion(
        id=key,
        weight=weight,
        question=question,
        anchors=[Anchor(score=score, text=text.strip()) for score, text in zip(CALIBRATED_SCORES, examples, strict=True)],
    )


FIRST_IMPRESSION = [
    criterion(
        "relevance",
        25,
        "Does this page speak to someone in my role, at a company like mine?",
        (
            (
                "The page opens with a domain parking notice for an unrelated service. Nothing in the visible content "
                "suggests that anyone with my responsibilities would benefit."
            ),
            (
                "A masthead promises to transform the future for everybody. The screenshots and navigation give me no "
                "clue what kind of work the company understands."
            ),
            (
                "The hero describes a real product category through its technical architecture. I can follow the "
                "diagram without finding any job or business situation that matches mine."
            ),
            (
                "Industry language appears in a customer logo strip. The product copy elsewhere still talks only to "
                "businesses in general, so I have to supply the connection."
            ),
            (
                "A section names my department among several possible buyers. Its only example concerns another "
                "department whose workflow and constraints are substantially different from my own."
            ),
            (
                "The page names my kind of team and one duty we actually perform. I can confirm the basic fit even "
                "though our circumstances receive no further attention."
            ),
            (
                "An illustrated use case follows a recurring task in my department. It leaves the leading actor and "
                "company stage ambiguous, but the described workflow looks familiar."
            ),
            (
                "Copy calls out a role comparable to mine and describes its day-to-day bottleneck. The page gives "
                "little indication of whether our size or operating model matters."
            ),
            (
                "A short vignette shows a team at our stage responding to a problem I recognize. I can picture the "
                "person using it, though the buying context is omitted."
            ),
            (
                "The opening names my role and a trigger that would send me looking for help. A follow-on example "
                "shows what that trigger costs when left unaddressed."
            ),
            (
                "Separate lines help my team and its leadership find the gains they each care about. A worked "
                "scenario still assumes resources my organization may lack."
            ),
            (
                "A customer example matches our responsibilities, stage, and staffing constraints. The example "
                "explains enough about the prior workflow for me to recognize our own situation."
            ),
            (
                "The page distinguishes close-fitting teams from similar teams with different constraints. Its "
                "representative scenario shows how our operating model changes both the problem and the proposed use."
            ),
            (
                "A role-specific path opens with a high-stakes decision I regularly face. It answers who owns the "
                "work, who approves the purchase, and when the solution is relevant."
            ),
            (
                "Examples cover two realistic variants of our situation, including one where we should choose a "
                "different approach. I can identify our fit and the limits without translation."
            ),
            (
                "On the first screen I recognize our exact trigger, decision, resources, and stakes. Subsequent "
                "examples anticipate conflicting stakeholder needs and let each reader verify the fit independently."
            ),
        ),
    ),
    criterion(
        "promise",
        20,
        "Is it clear what the product does and what would change for me?",
        (
            (
                "The first screen contains a broken widget and a generic error message. There is no product "
                "description, recognizable outcome, or usable path to learn the promise."
            ),
            (
                "A slogan promises that work will never be the same. The visuals are abstract, and I cannot identify "
                "the offering as a tool, service, or publication."
            ),
            (
                "A category label tells me this is workflow software. The rest of the copy repeats internal feature "
                "names without explaining why anyone would use them."
            ),
            (
                "A list of integrations implies that information moves between my tools. I still cannot say which "
                "task the product performs or what I get at the end."
            ),
            (
                "The page describes a task it automates and names a broad benefit. It leaves the input and expected "
                "result so vague that I cannot explain the change."
            ),
            (
                "I can repeat the basic promise to a colleague using one actual task. I would still need to see the "
                "product to learn how the job gets done."
            ),
            (
                "An example supplies a realistic starting input and names the output. The page skips the central "
                "action that makes the transformation possible, leaving one consequential gap."
            ),
            (
                "A diagram shows the input, action, and output in sequence. The promised business result is "
                "plausible, but readers must infer how it differs from their current process."
            ),
            (
                "Before and after views show where the work changes hands. A colleague can explain the improvement, "
                "though major preconditions are buried below the introductory walkthrough."
            ),
            (
                "The hero states the outcome and mechanism in ordinary language. An annotated example makes it clear "
                "what the software does and which decisions remain with me."
            ),
            (
                "A short sequence shows the gain in a normal workflow and names a material dependency. It offers few "
                "clues about how well the promise applies to unusual inputs."
            ),
            (
                "A worked example shows a typical case and a realistic limitation. Inputs, human decisions, and "
                "outputs are visible enough for my colleague to describe the promise accurately."
            ),
            (
                "The page quantifies the change for a defined scenario and explains what produced it. It separates "
                "the repeatable mechanism from outcomes that depend on the customer."
            ),
            (
                "An interactive walkthrough lets me trace both a normal case and a failure path. I can predict what "
                "changes, where manual work remains, and what must be true first."
            ),
            (
                "The page makes the outcome, prerequisites, and limits legible on first reading. A second realistic "
                "example independently confirms how the promise transfers to a different starting setup."
            ),
            (
                "The opening explanation survives an exact retelling to someone unfamiliar with the category. "
                "Observable demonstrations corroborate the promise under ordinary and difficult conditions and "
                "disclose every material dependency."
            ),
        ),
    ),
    criterion(
        "proof",
        25,
        "Is there evidence for the things I would need to believe?",
        (
            (
                "The page's evidence section is blank and its cited sources are missing. Even the screenshots cannot "
                "be opened, leaving every purchase-critical claim unsupported by observable material."
            ),
            (
                "The only support is a company-written superlative under the hero. There is no customer, timeframe, "
                "measurement, or artifact for me to inspect on my own."
            ),
            (
                "A popularity claim gives a large number with no definition. It could mean accounts created or "
                "serious usage, and nothing connects it to the result I care about."
            ),
            (
                "Several recognizable logos imply adoption. I cannot tell whether those companies paid for the "
                "product, tested it briefly, or simply use a related integration."
            ),
            (
                "An attributed quote praises convenience in general. It identifies a real customer, but gives no "
                "starting condition or outcome relevant to my actual purchasing decision."
            ),
            (
                "I can inspect one artifact that supports a relevant core claim. The page leaves the scale of the "
                "result or its application to teams like mine open."
            ),
            (
                "A case study names a credible buyer in a similar situation. It describes a concrete result but omits "
                "the baseline needed to tell how much changed."
            ),
            (
                "A chart shows before and after measurements for one customer. The dates and units are clear, though "
                "the sample and measurement method are still unexplained."
            ),
            (
                "The page connects its main claim to a named result with a source I can follow. Important secondary "
                "claims rely on customer anecdotes with incomplete context."
            ),
            (
                "Different artifacts substantiate the main claim and one supporting claim. Each includes context, "
                "although I would need a follow-up to understand how representative the examples are."
            ),
            (
                "A published case explains its baseline, method, and period of measurement. The page points out where "
                "its results may differ from what a team like mine can expect."
            ),
            (
                "Two independent sources corroborate the outcome using observable data. The supporting artifacts are "
                "current and pertinent, although evidence for one consequential edge case is thin."
            ),
            (
                "Every purchase-critical claim points to a checkable source or reproducible demonstration. The page "
                "distinguishes provider measurements from independent findings and explains differences in their "
                "results."
            ),
            (
                "The evidence includes representative outcomes, adverse cases, and any relevant selection limits. I "
                "can trace each number to its method and identify what still needs a buyer-side test."
            ),
            (
                "Independently verifiable results cover teams close to mine across realistic operating conditions. "
                "The page reports uncertainty and exceptions alongside typical results without making me hunt for "
                "qualifications."
            ),
            (
                "I can reproduce the core conclusions from current primary artifacts and independently assess their "
                "applicability. All material claims are corroborated across relevant cases, including credible "
                "examples of failure."
            ),
        ),
    ),
    criterion(
        "objections",
        20,
        "Are the doubts I would arrive with answered?",
        (
            (
                "The page hides material costs and promises zero risk under every condition. The available details "
                "contradict that assurance, and there is no place to verify the terms."
            ),
            (
                "An FAQ contains cheerful statements about ease and confidence. It never names a concrete concern I "
                "would need answered before involving a colleague or approving a purchase."
            ),
            (
                "A help link is present but leads to an index full of unrelated topics. I cannot find guidance on "
                "cost, deployment, or exposure of my data."
            ),
            (
                "The page acknowledges that setup might take time. It gives no indicative effort, prerequisites, or "
                "way to decide whether our resources will be enough."
            ),
            (
                "A FAQ answers a low-stakes concern using an example. My primary worry about cost or implementation "
                "is acknowledged with a request to contact sales for details."
            ),
            (
                "The main concern has a direct answer, such as a starting cost and the unit charged. I can judge "
                "basic feasibility while other material concerns remain unresolved."
            ),
            (
                "One consequential objection is answered with conditions and a realistic boundary. An additional "
                "concern receives a useful link, but the key detail remains several clicks deep."
            ),
            (
                "The page addresses the important cost and effort questions with indicative figures. It gives only a "
                "broad assurance about the operational risk that would concern an approver."
            ),
            (
                "A table outlines prerequisite work, pricing drivers, and a foreseeable downside. I can prepare a "
                "sensible internal discussion, though the page omits one common exception."
            ),
            (
                "Answers to the main doubts appear next to the claims that provoke them. Most include concrete "
                "conditions, and a reader can identify which concern needs a further check."
            ),
            (
                "The site addresses the expected questions with numbers, timelines, and direct references. An unusual "
                "but foreseeable situation still requires a conversation to establish applicable terms."
            ),
            (
                "A realistic transition example follows the work from preparation to deployment. The page identifies "
                "who bears the effort, the likely costs, and what happens if migration fails."
            ),
            (
                "A buyer and an approver can each reach the details relevant to their concerns. Contract terms, "
                "implementation evidence, and material limitations agree across the different paths."
            ),
            (
                "The page provides example costs, evidence of safeguards, and a clear recovery or exit path. It "
                "explains when exceptions apply and who is accountable for resolving them."
            ),
            (
                "A buyer can work through the common objections unaided, including awkward tradeoffs. The site offers "
                "primary references and a practical test for the few uncertainties unique to their organization."
            ),
            (
                "The page anticipates serious objections from every relevant stakeholder and resolves them with "
                "traceable specifics. It clearly identifies disqualifying cases and supplies independent ways to "
                "verify any material assurance."
            ),
        ),
    ),
    criterion(
        "next_step",
        10,
        "Is the next step proportionate to a first visit?",
        (
            (
                "Every visible action leads to a broken destination or an unrelated signup. I have no way to continue "
                "learning about the offering from the page."
            ),
            (
                "An unlabeled button moves me to the footer without revealing what happens. Navigation offers no "
                "clear path for a visitor who needs to see the product."
            ),
            (
                "A sales form demands direct contact details and a budget just to see a product description. I have "
                "no way to explore the material at my own pace."
            ),
            (
                "A trial is advertised but asks for payment information before explaining its terms. A visitor with "
                "an exploratory question cannot continue without accepting meaningful commitment."
            ),
            (
                "A short demo is available after providing a work email and phone number. The page gives little "
                "indication of what the demo shows or who follows up."
            ),
            (
                "A labeled link opens a relevant overview without payment or a call. It lets me learn one more thing, "
                "even though the deeper evaluation path asks for registration."
            ),
            (
                "The page offers a useful product tour beside a sales link. A visitor can remain anonymous, though "
                "the tour does not say which questions it will answer."
            ),
            (
                "I can pick between a documented walkthrough and a conversation. The buttons describe what opens, but "
                "the structured evaluation route still asks for unnecessary information."
            ),
            (
                "A role-specific example opens directly and shows what I can examine in a few minutes. The page "
                "explains how to continue when that example answers my first question."
            ),
            (
                "A preview clarifies time and commitment before I choose to act. I can browse freely, and a voluntary "
                "next step asks only for information needed to proceed."
            ),
            (
                "The page offers self-serve evidence and human help at visibly different commitment levels. The first "
                "meaningful action works without a form, though follow-up expectations are terse."
            ),
            (
                "An accessible trial or sandbox sets clear expectations about data and time. Visitors without the "
                "prerequisite can use an equally pertinent walkthrough without losing their place."
            ),
            (
                "Each primary next step maps to a real stage of evaluation and explains what follows. Visitors can "
                "easily reverse a choice and continue from the same point."
            ),
            (
                "I can verify a core claim immediately in a representative sample workflow. The handoff to deeper "
                "evaluation is transparent about effort, optional data, and whether anyone will contact me."
            ),
            (
                "The page adapts next steps to likely intent while keeping all paths discoverable. Every option "
                "provides a measurable piece of value and an easy exit before extra commitment."
            ),
            (
                "From the first screen I can test the promise in a realistic scenario with no unnecessary friction. "
                "Every subsequent commitment is unmistakable, reversible when possible, and proportionate to the "
                "evidence received."
            ),
        ),
    ),
]

META_CRITERIA = [
    criterion(
        "specificity",
        30,
        "Do anchors describe evidence a grader can observe and locate?",
        (
            (
                "Every entry is empty or punctuation. Nothing in the rubric connects a numerical score to evidence a "
                "grader could find in the material."
            ),
            (
                "The entire scale consists of adjectives such as excellent or terrible. A grader must invent a "
                "separate definition for every point on their own."
            ),
            (
                "Labels mention broad concepts like quality and usefulness. Even at the extremes there is no concrete "
                "description of what the grader should examine."
            ),
            (
                "A few anchors refer to a sensible object such as a customer quote. They give no details about what "
                "the quote contains or where value comes from."
            ),
            (
                "At least one point identifies an observable behavior with a concrete example. Many other entries "
                "still rely on ungrounded conclusions about whether a page is convincing."
            ),
            (
                "A grader could find the evidence described at the passing point and at least two others. The "
                "remaining anchors require interpretation beyond what the descriptions establish."
            ),
            (
                "Examples at the extremes and midpoint name actual page features with recognizable details. Several "
                "nearby scores still describe judgments in language a reviewer could interpret differently."
            ),
            (
                "A majority of entries specify an artifact or a visible omission. Some descriptions depend on "
                "inferred reader reactions without pointing to details that support those inferences."
            ),
            (
                "Most examples say what is present and how it relates to the question. A few rely on context from "
                "another anchor and become ambiguous when read alone."
            ),
            (
                "Across the ladder, concrete examples point to features a grader can locate in the input. One or two "
                "descriptions still leave the key observation implicit."
            ),
            (
                "Nearly all anchors describe observable combinations of evidence and context. Descriptions "
                "distinguish between what the page says and conclusions the grader can reasonably draw from it."
            ),
            (
                "Every anchor points to an observable case or absence and names a concrete detail. A small number of "
                "descriptions would benefit from a clearer location or source."
            ),
            (
                "Examples tell a reviewer both what to look for and what context makes it count. The instructions "
                "remain usable when the page expresses the same idea in different formats."
            ),
            (
                "A grader can cite specific material for each anchor and distinguish a claimed result from a verified "
                "one. Ambiguous or partial evidence receives explicit treatment where it matters."
            ),
            (
                "Independent readers can identify the same relevant signals across varied inputs. Examples clarify "
                "realistic exceptions without forcing graders to check details unrelated to the question."
            ),
            (
                "Every point supplies just enough observable evidence to ground a replicable finding across ordinary "
                "and difficult cases. The rubric handles missing, contradictory, and alternative evidence without "
                "assuming unseen facts."
            ),
        ),
    ),
    criterion(
        "progression",
        30,
        "Do neighboring anchors represent discernible increases in quality?",
        (
            (
                "Anchor descriptions are missing or repeat the same example at every score. There is no observable "
                "direction of change anywhere on the scale."
            ),
            (
                "Differences consist entirely of stronger praise or criticism. The descriptive case stays identical, "
                "so adjacent grades depend on the grader's taste in adjectives."
            ),
            (
                "The low end differs from the high end through one coarse distinction. Long stretches in the middle "
                "are paraphrases that provide no way to place work accurately."
            ),
            (
                "Several adjacent entries change a detail, but it often has little bearing on the criterion. Some "
                "later points even describe weaker cases than earlier ones."
            ),
            (
                "The rubric has a recognizable direction with concrete changes at wider intervals. At least one large "
                "region lumps together neighboring points under essentially the same conditions."
            ),
            (
                "The main progression is usable around passing and at the extremes. Several neighboring cases "
                "elsewhere still overlap enough to make the exact grade uncertain."
            ),
            (
                "A grader can place familiar examples into distinct score bands. Some adjacent points within a band "
                "distinguish wording or quantity with unclear relevance to the intended outcome."
            ),
            (
                "Most neighboring descriptions add a salient detail or remove a meaningful deficit. A few remaining "
                "transitions are nominal improvements or use unrelated examples with no ordering rationale."
            ),
            (
                "The ladder progresses by increasing evidence, relevance, or coverage where it matters. One or two "
                "adjacent cases still require an inferred reason for the higher grade."
            ),
            (
                "A reviewer can articulate the observable step at almost every transition. The remaining gaps occur "
                "chiefly at unusually difficult or unusually strong cases on the scale."
            ),
            (
                "Common borderline cases near 50 and in the successful range have clear discriminators. The "
                "differences feel consequential without overclaiming how precisely a single observation predicts the "
                "result."
            ),
            (
                "Each neighboring step introduces a specific improvement along the same criterion. The scale retains "
                "an intelligible direction when different but equally valid examples are substituted."
            ),
            (
                "Useful discriminators carry through both broad jumps and five-point increments. The progression "
                "explains why evidence at a higher point warrants more credit even when artifacts differ."
            ),
            (
                "The ladder handles realistic tradeoffs between coverage and depth without reversals. A reviewer can "
                "point to the exact missing or added evidence that separates close cases."
            ),
            (
                "Pairs near the strongest standards distinguish completeness, verification, and limits through "
                "observable changes. Equivalent wording and decorative signals cannot plausibly move a case up the "
                "ladder."
            ),
            (
                "Each transition adds consequential evidence or satisfies a defensible higher standard. The complete "
                "ordering remains stable across genuine borderline cases, including unusual evidence and conflicting "
                "signals."
            ),
        ),
    ),
    criterion(
        "scale",
        25,
        "Does the rubric reserve 50 for barely adequate work and 100 for a near-perfect case?",
        (
            (
                "The scores attach to random cases or reverse the usual direction. The examples give a grader no way "
                "to distinguish failure from adequate performance."
            ),
            (
                "The best score describes an ordinary minimum requirement. Serious deficiencies appear at passing "
                "points, leaving virtually no room to distinguish strong work from weak work."
            ),
            (
                "Several milestones express different levels but the midpoint describes a clear failure. Strong cases "
                "top out early, making high values little more than duplicates."
            ),
            (
                "The bottom and top broadly indicate poor and good work. The scale has no explicit passing boundary "
                "and treats meeting ordinary expectations as exceptional."
            ),
            (
                "Some lower scores describe omissions and a few upper ones demand mastery. The cases at 40 and 50 do "
                "not draw a recognizable line between failing and passing."
            ),
            (
                "The example at 50 meets the minimum need in a basic case. The scale remains compressed near the top "
                "or gives weak examples too much credit lower down."
            ),
            (
                "The rubric makes its pass boundary credible and gives the upper end moderately demanding examples. "
                "It still treats routine competent work as unusually close to perfect."
            ),
            (
                "Failures below 50 become less severe in recognizable steps. A realistic competent case sits above "
                "the boundary, although the gap between strong and exceptional remains uneven."
            ),
            (
                "Passing work is useful while still having material weaknesses. Strong scores demand substantial "
                "improvement, though one high-end point reaches the maximum without resolving important limits."
            ),
            (
                "Examples near the boundary show why one case fails and the other barely qualifies. High scores "
                "require well-supported work that becomes progressively harder to achieve."
            ),
            (
                "The low end distinguishes absent, contradictory, and nearly adequate material. The high end "
                "explicitly separates dependable performance from work demonstrating exceptional coverage or "
                "strength."
            ),
            (
                "The score distribution fits realistic inputs, from unusable through exceptional. The 100-point "
                "example meets all requirements under representative conditions and addresses meaningful limits."
            ),
            (
                "Each failing score captures a different degree of deficiency, and 50 clears only the core hurdle. "
                "Upper points become more demanding without changing the criterion."
            ),
            (
                "Typical strong work receives clearly positive scores with ample room to improve. Near-perfect "
                "examples require tested, complete performance under challenging conditions and visible evidence of "
                "completeness."
            ),
            (
                "The rubric makes both the passing threshold and upper distinctions credible to independent "
                "reviewers. It reserves the highest marks for work robust to foreseeable counterexamples and "
                "tradeoffs."
            ),
            (
                "Concrete cases place severe failure, threshold performance, competence, and exceptional work exactly "
                "where a reviewer expects. The maximum handles realistic worst-case complications and leaves no "
                "consequential shortcoming."
            ),
        ),
    ),
    criterion(
        "fit",
        15,
        "Do the questions and weights fit the task and audience while transferring to comparable inputs?",
        (
            (
                "The questions assess a different product or activity from the stated brief. Answers from the "
                "intended audience have no plausible relationship to the resulting score."
            ),
            (
                "The rubric favors a particular brand and awards points for its name. Comparable offerings would lose "
                "credit even when they solve the user's task in a better way."
            ),
            (
                "Questions are generic preferences such as whether a design looks nice. They miss the audience's "
                "actual decision and make nearly any criterion weight assignment seem arbitrary."
            ),
            (
                "A question reflects a real audience concern, but most of the rubric assesses unrelated features. The "
                "heaviest weight falls on a minor detail that rarely affects the task."
            ),
            (
                "Several items are relevant, though they double-count the same outcome or assume one specific "
                "solution. A competing approach could be unfairly marked low for taking a different route."
            ),
            (
                "The rubric measures core factors needed for the stated task. It can score ordinary alternatives "
                "fairly, but gives little attention to one consequential audience constraint."
            ),
            (
                "The main questions reflect the intended audience and distinguish some priorities. One important "
                "issue is covered only indirectly, and an oversized weight could misorder reasonable alternatives."
            ),
            (
                "A reviewer can see why most questions matter to the decision. The rubric transfers to visibly "
                "different approaches, though one criterion still rewards a preferred implementation detail."
            ),
            (
                "Topics cover the key needs with largely distinct questions. Weights mostly follow the audience's "
                "priorities, and a comparison is possible without knowing which offering belongs to the project."
            ),
            (
                "What matters most to the audience receives the greatest emphasis. The main questions assess "
                "observable outcomes and work for credible offerings with different mechanisms."
            ),
            (
                "The rubric represents the full task with little overlap and explains fit through relevant "
                "constraints. Its weights favor evidence that materially changes the audience's decision."
            ),
            (
                "Questions target distinct decisions or needs grounded in the brief. Independent examples and "
                "credible alternatives can earn high scores without copying the product's wording or approach."
            ),
            (
                "The rubric preserves fairness across likely alternatives while capturing audience-specific "
                "requirements. A reviewer can justify each weight by its consequences for the intended task."
            ),
            (
                "Coverage includes realistic buyer and user tradeoffs without double counting. Comparable inputs can "
                "be assessed consistently even when evidence appears in substantially different forms."
            ),
            (
                "Every criterion is tied to a meaningful outcome or decision, with suitable relative weight. "
                "Representative edge cases confirm that the rubric rewards fit regardless of vendor, style, or "
                "implementation."
            ),
            (
                "The rubric captures every material need, priority, and defensible tradeoff for the intended task. "
                "Its distinct questions and weights generalize across realistic alternatives and resist brand or "
                "presentation bias."
            ),
        ),
    ),
]
