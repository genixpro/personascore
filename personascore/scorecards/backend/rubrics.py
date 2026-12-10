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
        "Audience fit",
        (
            (
                "An unrelated domain parking notice fills the page. Nothing visible connects the service to my "
                "responsibilities."
            ),
            (
                "The headline promises change for everyone. Neither the screenshots nor the navigation suggest "
                "which jobs the company understands."
            ),
            (
                "An architecture diagram explains the product category. I can follow it without recognizing a "
                "situation from my work."
            ),
            "Customer logos hint at my industry, but the product copy leaves me to infer the connection.",
            (
                "My department appears on a buyer list. The only example assumes a different department's "
                "workflow and constraints."
            ),
            "The page names my team and a duty we perform, giving me enough to confirm basic fit.",
            (
                "An illustrated use case follows a familiar task, though the person doing it and company stage "
                "remain unclear."
            ),
            "The copy names my role and its daily bottleneck, leaving company size and operating model unspecified.",
            "A team at our stage faces a recognizable problem. I can picture the user but lack the buying context.",
            (
                "The opening identifies my role and buying trigger. An example shows what leaving that trigger "
                "unaddressed costs."
            ),
            "Team members and leaders can find their own benefits, though the example assumes resources we may lack.",
            (
                "A customer story matches our stage, responsibilities, and staffing. Its description of the prior "
                "workflow feels familiar."
            ),
            (
                "A scenario distinguishes teams like ours from similar teams whose operating constraints call for "
                "a different use."
            ),
            "A role-specific path explains a decision I face, who owns it, who approves spending, and when to act.",
            (
                "Two plausible variants of our situation show where the product fits and when we should choose "
                "another approach."
            ),
            (
                "The opening captures our trigger, resources, decision, and stakes. Examples let stakeholders "
                "with conflicting needs independently verify fit."
            ),
        ),
    ),
    criterion(
        "promise",
        20,
        "Product promise",
        (
            ("A broken widget and error message occupy the first screen. I cannot find a product description or outcome."),
            (
                "An abstract slogan promises to transform work. I cannot tell whether the offering is software, "
                "services, or content."
            ),
            (
                "A category label identifies workflow software, followed by internal feature names that leave "
                "their purpose unclear."
            ),
            ("Integrations suggest data moves between tools. I cannot identify the task performed or the result delivered."),
            "The page names an automated task and broad benefit, leaving its inputs and results unclear.",
            "I can explain the basic promise through one real task, though how the product delivers remains unclear.",
            "An example identifies a realistic input and output but skips the action that connects them.",
            (
                "A diagram follows input through action to output. Readers must infer what improves over their "
                "current process."
            ),
            (
                "Before-and-after views explain the handoff and improvement. Important prerequisites appear only "
                "below the introductory walkthrough."
            ),
            (
                "The headline explains the mechanism and outcome. An annotated example distinguishes software "
                "actions from decisions I still make."
            ),
            (
                "A typical workflow illustrates the gain and a material dependency, leaving unusual inputs "
                "largely unexplained."
            ),
            (
                "A worked example identifies inputs, decisions, outputs, and a realistic limitation clearly "
                "enough for a colleague to retell."
            ),
            (
                "A quantified scenario connects the improvement to its cause and separates repeatable results "
                "from customer-dependent outcomes."
            ),
            (
                "A walkthrough covers success and failure, showing what changes, what remains manual, and which "
                "prerequisites matter."
            ),
            (
                "The outcome, prerequisites, and limits are clear on first reading. A second example confirms "
                "transfer to another setup."
            ),
            (
                "A newcomer can retell the promise accurately. Demonstrations verify ordinary and difficult cases "
                "and disclose every material dependency."
            ),
        ),
    ),
    criterion(
        "proof",
        25,
        "Evidence for claims",
        (
            (
                "The evidence section is empty, cited sources are missing, and even screenshots cannot "
                "substantiate a purchase-critical claim."
            ),
            "A company superlative is the only support. I can inspect no customer result, measurement, or artifact.",
            (
                "An undefined popularity figure could count signups or active users. Its connection to my desired "
                "outcome is unclear."
            ),
            (
                "Recognizable logos imply adoption without distinguishing paying customers, brief trials, or "
                "users of a related integration."
            ),
            (
                "A named customer praises convenience without describing a starting condition or outcome relevant "
                "to my decision."
            ),
            "One inspectable artifact supports a core claim, leaving its scale or relevance to teams like mine open.",
            "A comparable buyer reports a concrete result but omits the baseline needed to judge the change.",
            (
                "A customer chart gives before-and-after dates and units while leaving the sample and measurement "
                "method unexplained."
            ),
            (
                "A traceable result supports the main claim. Important secondary claims rely on anecdotes with "
                "incomplete context."
            ),
            (
                "Separate artifacts substantiate the main claim and a supporting claim, though how representative "
                "they are remains unclear."
            ),
            (
                "A published case gives its baseline, method, and measurement period and explains where our "
                "results could differ."
            ),
            (
                "Two independent, current sources corroborate the outcome with data, though evidence for a "
                "consequential edge case is thin."
            ),
            (
                "Every critical claim has a checkable source or demonstration. The page explains differences "
                "between provider and independent measurements."
            ),
            (
                "Typical and adverse results include selection limits and traceable methods. I can identify what "
                "still requires buyer-side testing."
            ),
            (
                "Verifiable findings cover comparable teams under realistic conditions, with exceptions and "
                "uncertainty reported alongside typical results."
            ),
            (
                "Current primary artifacts let me reproduce the conclusions and assess applicability. "
                "Corroborating cases cover both success and failure."
            ),
        ),
    ),
    criterion(
        "objections",
        20,
        "Buyer objections",
        (
            ("The page hides material costs and promises zero risk despite contradictory details and unverifiable terms."),
            "A cheerful FAQ promises ease without addressing a concern that would affect approval or a purchase.",
            "Help links lead to unrelated topics. I cannot locate details on cost, deployment, or data exposure.",
            (
                "The page acknowledges setup time without estimating effort, naming prerequisites, or helping me "
                "judge our capacity."
            ),
            (
                "An example resolves a minor objection, while my main cost or implementation concern requires "
                "contacting sales."
            ),
            (
                "A direct answer gives a starting cost and unit, enough to judge feasibility despite other "
                "unresolved concerns."
            ),
            (
                "One consequential objection has a conditional answer and boundary. Relevant details for another "
                "sit several clicks away."
            ),
            (
                "Cost and effort estimates address important questions. An approver's operational risk gets only "
                "a broad assurance."
            ),
            (
                "A table covers prerequisites, pricing drivers, and a downside, helping me prepare for discussion "
                "despite one missing exception."
            ),
            (
                "Answers appear beside the claims that prompt them, with concrete conditions and an identifiable "
                "concern to verify."
            ),
            (
                "Numbers, timelines, and references settle expected questions. One foreseeable exception still "
                "requires a conversation about terms."
            ),
            "A transition example identifies who does the work, likely costs, and what happens if migration fails.",
            (
                "Buyer and approver paths surface relevant contract terms, implementation evidence, and "
                "limitations that agree across both paths."
            ),
            (
                "Example costs, documented safeguards, and a recovery path clarify when exceptions apply and who "
                "resolves them."
            ),
            (
                "Buyers can resolve common objections and tradeoffs unaided. Primary sources and practical tests "
                "address organization-specific uncertainties."
            ),
            (
                "Traceable specifics address each stakeholder's serious concerns, disclose disqualifying cases, "
                "and enable independent verification of material assurances."
            ),
        ),
    ),
    criterion(
        "next_step",
        10,
        "Next step commitment",
        (
            "Every visible action is broken or leads to unrelated signup. I cannot continue exploring the offering.",
            "An unlabeled button jumps to the footer, and navigation offers no clear way to see the product.",
            "Viewing even a product description requires a sales form with contact details and a budget.",
            (
                "The trial asks for payment details before explaining terms, leaving exploratory visitors without "
                "a low-commitment path."
            ),
            "A demo requires work email and phone. The page barely explains its contents or who follows up.",
            ("A labeled link opens a relevant overview without payment or a call. Deeper evaluation requires registration."),
            "An anonymous tour sits beside a sales link, though its scope is unclear before entering.",
            (
                "Labeled buttons distinguish a walkthrough from a conversation, but the evaluation route still "
                "requests unnecessary information."
            ),
            ("A role-specific example opens directly, shows what takes minutes to examine, and explains where to continue."),
            (
                "A preview explains time and commitment. Browsing is open, and the optional handoff requests only "
                "necessary information."
            ),
            (
                "Self-service evidence and human help have distinct commitments. The first useful action is open, "
                "while follow-up expectations remain vague."
            ),
            (
                "A sandbox explains data and time requirements. Visitors lacking prerequisites can switch to a "
                "relevant walkthrough without losing their place."
            ),
            (
                "Each action fits an evaluation stage, previews what follows, and lets visitors reverse course "
                "without losing progress."
            ),
            (
                "A sample workflow tests a core claim immediately. The handoff discloses effort, optional data, "
                "and future contact."
            ),
            (
                "Discoverable paths accommodate different intentions. Each delivers a measurable benefit and "
                "offers an exit before asking for more commitment."
            ),
            (
                "The first screen offers a realistic test. Later commitments are clear, proportionate to evidence "
                "received, and reversible where possible."
            ),
        ),
    ),
]

META_CRITERIA = [
    criterion(
        "specificity",
        30,
        "Observable evidence",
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
        "Score progression",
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
        "Scale calibration",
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
        "Fit to task",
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
