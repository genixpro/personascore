# pyright: strict
"""The fixed rubrics describe observable examples at every point on the calibrated scale."""

from personascore.general.backend.store.scorecards import CALIBRATED_SCORES, Anchor, Criterion


def criterion(key: str, weight: int, title: str, examples: tuple[str, ...]) -> Criterion:
    """Pair one authored example per line with the exact score scale."""
    return Criterion(
        id=key,
        weight=weight,
        title=title,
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
                "Most examples say what is present and how it relates to the title. A few rely on context from "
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
                "realistic exceptions without forcing graders to check details unrelated to the title."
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
                "A title reflects a real audience concern, but most of the rubric assesses unrelated features. The "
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


# How well a drawn candidate works as a persona's portrait (scorecards/backend/portraits.py). The job the picture
# should show is named in the card's description. Exaggeration is not rewarded for its own sake: a portrait must
# look professional in business software, so zany proportions and gag details score below passing on polish.
PORTRAIT = [
    criterion(
        "job_at_a_glance",
        30,
        "Job reads at a glance",
        (
            (
                "The figure wears plain clothes, holds nothing and stands before an empty background. No object, "
                "garment or gesture relates to any occupation."
            ),
            (
                "The outfit and prop belong to a clearly different trade than the intended job, such as a chef's hat "
                "on an accountant. A viewer would confidently name the wrong occupation."
            ),
            (
                "The picture shows a hobby or leisure moment, such as holding a coffee cup or a pet. It suggests a "
                "personality but no line of work."
            ),
            (
                "The only work cue is generic business dress, such as a blazer or collared shirt. It fits the "
                "intended job and hundreds of unrelated ones equally."
            ),
            (
                "A laptop, phone or clipboard is the single prop. It says office worker but nothing about which "
                "department or duty the intended job involves."
            ),
            (
                "The clothing or setting places the person in the right broad sector, such as healthcare, factory, "
                "shop or office. The kind of work done there stays unclear."
            ),
            (
                "The right sector is clear and one small detail, such as a lanyard or a chart, hints at the function. "
                "A viewer would name a neighbouring role first."
            ),
            (
                "One prop is specific to the intended job's function, such as a spreadsheet chart for finance, while "
                "the outfit is generic office wear that would suit any department."
            ),
            (
                "The function-specific prop is the largest object in the picture, but the clothing is everyday casual "
                "wear that says nothing about the profession or its seniority."
            ),
            (
                "Two cues agree: the prop and one garment or piece of headwear are both specific to the intended "
                "profession, though a third element, such as the pose, is neutral."
            ),
            (
                "The full outfit is the profession's recognised uniform or dress from head to waist, but the object "
                "in hand is an obscure specialist tool that outsiders would not recognise."
            ),
            (
                "The prop is the profession's popular cliche, such as a headset for support or a hard hat for a "
                "plant. The outfit agrees, and a first guess names the job family."
            ),
            (
                "The person is caught mid-task: the hands operate the cliche prop the way the job demands, such as "
                "typing while wearing a headset, and the outfit matches."
            ),
            (
                "Rank or specialty is visible as well as the profession, for example an executive's suit worn with "
                "the trade's tool, or a supervisor's clipboard carried with safety gear."
            ),
            (
                "Every visible element belongs to the intended job, including its seniority, and the main prop is "
                "large enough to recognise when the image is thumbnail sized."
            ),
            (
                "Filled in solid black, the outline of figure, headwear and prop would still identify the job. In "
                "colour, every element confirms the exact role and nothing is ambiguous."
            ),
        ),
    ),
    criterion(
        "distinct_individual",
        20,
        "Distinct individual",
        (
            (
                "A featureless stock figure: a circle head with dots for eyes, no hairstyle, no build and no "
                "expression. It is interchangeable with any placeholder avatar."
            ),
            (
                "The face and body follow average default proportions. Hair colour alone separates this person from "
                "other avatars drawn in the same style."
            ),
            (
                "Skin tone and hair differ from a default figure, but head shape, nose, jaw, build and expression are "
                "the standard template seen on every avatar."
            ),
            (
                "One accessory such as glasses or a beard is individual. Remove it and the remaining face and body "
                "would match the generic template."
            ),
            (
                "The hairstyle is specific and unusual, yet the head underneath is the standard oval with regular "
                "features, an average build and a neutral mouth."
            ),
            (
                "Either the face shape or the body build is recognisably particular, such as a long face or a stocky "
                "frame, while everything else follows the template."
            ),
            (
                "Face shape and build are both particular to this person. The expression is a polite default smile "
                "that reveals no temperament."
            ),
            (
                "Face shape, build and hairstyle are all particular, and the person's approximate age can be read "
                "from lines, hair or posture."
            ),
            (
                "The brows and mouth together show a specific mood, such as wry, brisk or patient, on a face and "
                "build that are already particular."
            ),
            (
                "Two facial features are individual, such as a prominent nose and a narrow chin, lightly emphasised "
                "so the face would be recognised again in a different pose."
            ),
            (
                "The posture carries character as well as the face, such as an upright bearing or a relaxed lean, and "
                "it matches the mood of the expression."
            ),
            (
                "Face, hair, build, age and bearing together describe one specific person. Placed among twenty "
                "avatars in the same style, no other would be confused with this one."
            ),
            (
                "The individuality survives at chip size: head shape, hairstyle and colouring alone would identify "
                "this person among the other avatars."
            ),
            (
                "A viewer could describe the person's temperament and approximate age from the picture, and the "
                "clothing choices reflect that same personality."
            ),
            (
                "Small personal details, such as how the glasses sit or how a sleeve is rolled, add to an already "
                "specific face, build and bearing, with emphasis kept light."
            ),
            (
                "A fully realised individual a viewer would recognise days later: specific face, hair, build, age, "
                "bearing and personal details, all coherent, with proportions kept believable."
            ),
        ),
    ),
    criterion(
        "professional_polish",
        20,
        "Professional polish",
        (
            (
                "The picture is a crude doodle or a chaotic joke image, with scribbled lines and nothing a business "
                "product could display."
            ),
            (
                "The figure is a zany slapstick cartoon: bulging eyes, a huge gaping grin, flailing limbs or motion "
                "lines, like a children's comic."
            ),
            (
                "The head is several times too large for a tiny body, in bobblehead or mascot proportions, and the "
                "pose is a comic stunt such as leaping or running."
            ),
            (
                "A feature is stretched into a gag, such as an enormous nose, chin or mass of hair that dominates the "
                "figure, so the picture reads as a joke about the person."
            ),
            (
                "Proportions are broadly human, but the expression is a wide manic grin or a wink and the pose is "
                "theatrical, like a game-show host."
            ),
            (
                "A friendly cartoon with a clearly enlarged head and a broad smile. It is tidy enough for a casual "
                "consumer app but would look playful in a business report."
            ),
            (
                "The head is only slightly enlarged and the pose is natural, but gag details such as sparkles, sweat "
                "drops, steam or smiley faces appear around the figure or on props."
            ),
            (
                "Human proportions and a natural pose without gag details. The expression is an exaggerated beaming "
                "smile that feels like an advertising mascot."
            ),
            (
                "Proportions, pose and expression are all calm and natural. The line work is wobbly or the colours "
                "are garish, so the finish looks amateur."
            ),
            (
                "A calm, natural figure with steady lines and a harmonious palette. The clothing is drawn carelessly, "
                "creased or ill-fitting in a way the job would not wear."
            ),
            (
                "Tidy, calm and well dressed for the job. Some comic-strip mannerism remains, such as rubbery arms or "
                "oversized hands."
            ),
            (
                "Believable adult proportions, a composed friendly expression, a natural working pose, job-"
                "appropriate dress and clean, steady line. It would suit a business software interface."
            ),
            (
                "The restraint of an editorial illustration: features are lightly emphasised and never distorted, "
                "detail is economical, and nothing in the picture is played for laughs."
            ),
            (
                "The portrait would sit comfortably in a business magazine or on a company's team page: poised, well "
                "groomed and confident, with consistent finish across face, hands and clothing."
            ),
            (
                "Composition, colour and line are balanced with a designer's care, and the person conveys a quiet "
                "authority suited to the seniority of the job."
            ),
            (
                "A portrait a design-led software company would commission: composed, credible and refined in every "
                "element, with character expressed through subtle emphasis only."
            ),
        ),
    ),
    criterion(
        "kind_portrayal",
        10,
        "Kind, dignified portrayal",
        (
            (
                "The drawing ridicules the person's ethnicity, gender, age, disability or body through a demeaning "
                "stereotype or a grotesque distortion."
            ),
            (
                "The person is drawn as repulsive or stupid, with details such as drool, crossed eyes or filth, so "
                "the picture invites contempt."
            ),
            ("The person looks unwell: grey or sallow skin, heavy dark bags under the eyes, or a gaunt and exhausted face."),
            (
                "The person scowls, sneers or glares with hostility, so a viewer would expect them to be unpleasant "
                "to deal with."
            ),
            (
                "The largest exaggeration lands on a feature people are commonly teased about, such as weight or "
                "baldness, and the expression is sour, so the joke is on the person."
            ),
            (
                "The person appears healthy but blank: a flat mouth, expressionless eyes and no warmth, neither "
                "insulting nor appealing."
            ),
            (
                "The person appears healthy with a faint polite smile. One exaggerated feature reads as slightly "
                "unflattering, though nothing in the picture is mocking."
            ),
            (
                "Natural healthy skin colour and a relaxed, pleasant face. The person seems tired or distracted "
                "rather than engaged with their work."
            ),
            (
                "A friendly smile and healthy colouring make the person approachable, although the pose makes them "
                "seem unsure or clumsy at the job."
            ),
            (
                "The person looks healthy, friendly and competent, handling the prop with ease. Exaggerated features "
                "are neutral rather than flattering."
            ),
            (
                "A warm, open expression and a confident pose. Every exaggerated feature is drawn with rounded, "
                "gentle shapes that make it endearing."
            ),
            (
                "The humour comes only from the job's props and outfit. The person is warm and capable, and no bodily "
                "feature is the subject of a joke."
            ),
            (
                "The person looks warm, capable and good-humoured, as if enjoying the work. A real member of that "
                "profession would be comfortable using it as a profile picture."
            ),
            (
                "The person is charming and dignified, with bright eyes and a confident smile. Age, build and "
                "features are drawn as attractive parts of their character."
            ),
            (
                "The portrait flatters the profession: the person appears skilled, trusted and happy, and a viewer "
                "would want this person as a colleague."
            ),
            (
                "An affectionate tribute in which health, warmth, skill and humour are all evident, and every "
                "exaggeration celebrates the person and the profession."
            ),
        ),
    ),
    criterion(
        "small_size_face",
        10,
        "Face readable when small",
        (
            (
                "No face is visible: the head is outside the frame, turned away from the viewer or completely covered "
                "by an object."
            ),
            ("Part of the face is cut off by the image edge or hidden behind a prop, so one or both eyes cannot be seen."),
            (
                "The figure is a distant full-length person surrounded by empty space. The head is under a tenth of "
                "the image height and its features are specks."
            ),
            (
                "Eyes and mouth are drawn as single hairline strokes on a head about an eighth of the image height, "
                "and would vanish in a small thumbnail."
            ),
            ("The head is about a sixth of the image height and a hand, tool or hat brim overlaps part of the face."),
            (
                "The head is unobstructed and about a fifth of the image height. Eyes are visible as dots, but the "
                "mouth shape is too fine to read when shrunk."
            ),
            (
                "The facial features are pale or thin-lined, with brows barely darker than the skin, on a head nearly "
                "a quarter of the image height, so the expression fades at a distance."
            ),
            (
                "The head is a quarter of the image height, with eyes, brows and mouth drawn in bold dark strokes. It "
                "sits low or far to one side of the frame."
            ),
            (
                "The head is a quarter of the image height, boldly drawn and placed in the upper half. A prop or "
                "raised hand sits close beside it and would crowd a circular crop."
            ),
            (
                "Glasses glare, a fringe or a hat shadow partly covers the eyes, on a head that is otherwise large, "
                "nearly a third of the image height, with clear space around it."
            ),
            (
                "Eyes, brows and mouth are bold and fully uncovered on a head a third of the image height, placed in "
                "the upper half with empty margin on both sides."
            ),
            (
                "The head is a third of the image height, boldly drawn, and framed entirely by the solid colour "
                "circle, which gives strong contrast on every side of the face."
            ),
            (
                "The expression is formed by large simple shapes, such as wide eyes and a broad smile, on a head of a "
                "third of the image height, and stays readable when the image is very small."
            ),
            (
                "The head is slightly more than a third of the image height, horizontally centred, clear of all "
                "props, and the expression could be read from across a room."
            ),
            (
                "A circle drawn tightly around the head contains the complete hairstyle, any headwear and the full "
                "face, with no prop or hand intruding into it."
            ),
            (
                "A tight circular crop of the head works as a finished tiny avatar: centred, complete, high contrast, "
                "with expression and headwear recognisable at the size of a fingernail."
            ),
        ),
    ),
    criterion(
        "clean_drawing",
        10,
        "Clean, on-style drawing",
        (
            ("The image is a photograph, a 3D render or an abstract pattern rather than a flat cartoon of one person."),
            (
                "The figure is badly malformed: a distorted or duplicated face, limbs growing from the wrong place, "
                "or two people merged together."
            ),
            (
                "A plain anatomy error is visible, such as a third hand, a missing arm, six fingers or a joint "
                "bending the wrong way."
            ),
            (
                "The figure is correctly formed, but the rendering uses soft gradients, airbrushed shading, textures "
                "or painterly brush marks instead of flat colour."
            ),
            (
                "A flat-colour cartoon with correct anatomy, but readable words, numbers or logos appear on a screen, "
                "paper, badge or sign."
            ),
            (
                "No real words can be read, but rows of scribbles imitating writing fill a page or screen, or five or "
                "more unrelated background objects surround the figure."
            ),
            (
                "Flat colour, correct anatomy and no lettering of any kind. The background contains scenery or "
                "several shapes instead of a single circle on a plain field."
            ),
            (
                "Flat colour on a plain cream field with one solid circle behind the figure. Outlines are black or "
                "mixed colours, and vary noticeably in thickness."
            ),
            (
                "Flat colour, a single circle on cream and dark-teal outlines. One hand or the prop is drawn "
                "awkwardly, such as fingers that do not grip the object."
            ),
            (
                "Flat colour, a single circle on cream, even dark-teal outlines and sound hands. The pose is stiff or "
                "symmetrical, like a mannequin facing straight ahead."
            ),
            (
                "Every style rule holds and the pose is a natural three-quarter turn. Interior detail is busy, with "
                "many small lines on clothing or hair."
            ),
            (
                "Flat matte fills, even bold dark-teal outlines, sparse interior lines, one flat shadow shape per "
                "form, a single solid circle on cream, a natural pose, and no lettering or writing-like marks."
            ),
            (
                "The house style is complete, and hands and held objects are drawn confidently: fingers wrap the prop "
                "convincingly and overlapping shapes stay clear."
            ),
            (
                "The house style is complete and wordless, and the figure is shown from the waist up with the full "
                "hairstyle and prop inside the frame and comfortable margins."
            ),
            (
                "Style, framing and wordlessness are all met, and the palette is limited to a few harmonious flat "
                "colours with the circle's colour clearly dominant behind the figure."
            ),
            (
                "A flawless house-style illustration: nothing cropped, nothing lettered, natural anatomy and pose, "
                "even dark-teal line, flat matte colour and one solid circle on cream."
            ),
        ),
    ),
]

# The faults an image model leaves in a portrait. A candidate below 50 on either criterion is rejected before its
# appeal is graded: scorecards have no veto criterion, so the reject line is applied by code.
PORTRAIT_DEFECTS = [
    criterion(
        "anatomy",
        50,
        "Correct anatomy",
        (
            ("The figure is not a single person: two bodies are merged together, or the head or torso appears twice."),
            (
                "A whole extra limb is visible, such as a third arm or a third hand, or a hand grows from the torso "
                "or floats detached beside the body."
            ),
            (
                "A facial feature is malformed: an eye is duplicated, missing or melted into the cheek, or the mouth "
                "sits partly off the face."
            ),
            (
                "A hand has the wrong number of digits, six or more fingers or only two or three, and the error is "
                "plain without zooming in."
            ),
            (
                "A joint bends in an impossible direction, or one arm is far too long or too short for the body, so "
                "no real person could hold the pose."
            ),
            (
                "The person has exactly two arms and two hands in the right places, but one hand is a shapeless blob "
                "whose fingers cannot be counted."
            ),
            (
                "Two arms and two hands with separable fingers, but the fingers of one hand pass through or melt into "
                "the object it holds."
            ),
            (
                "Limbs and hands are correct in number and position. One grip is implausible: the prop floats near "
                "the palm instead of being held."
            ),
            (
                "Limbs, hands and grip are plausible. The neck, a shoulder or a wrist joins at a slightly wrong angle "
                "that looks stiff but not impossible."
            ),
            (
                "Proportions are consistent, but a finger or thumb is hidden in a way that leaves the digit count on "
                "one hand uncertain."
            ),
            (
                "The body is sound throughout apart from a small proportion slip, such as one hand noticeably larger "
                "than the other."
            ),
            (
                "Exactly two arms and two hands, every visible hand showing a thumb and no more than four fingers, "
                "all joints bending naturally, each prop clearly held."
            ),
            (
                "Every limb can be traced from shoulder to fingertip without doubt, and outlines cleanly separate "
                "overlapping arms, props and torso."
            ),
            (
                "Both hands are fully visible and well formed with a natural gesture, and shoulders, elbows and "
                "wrists form a relaxed, believable pose."
            ),
            (
                "Fingers wrap around the props in the correct order, and the weight and balance of the body look "
                "natural for the action shown."
            ),
            (
                "A figure an anatomy teacher would accept in simplified cartoon form: correct count, proportion, "
                "joints, grip and balance, with nothing uncertain anywhere."
            ),
        ),
    ),
    criterion(
        "lettering",
        50,
        "Free of lettering",
        (
            (
                "Large words or a caption fill part of the image, such as a name, title or slogan written across the "
                "background."
            ),
            "A speech bubble, sign or banner in the picture contains a readable phrase or sentence.",
            "A readable word appears on a prop, such as a product label, a book title or a button with text.",
            (
                "Readable digits appear, such as a clock time, a price, a calculator display or numbers printed on a "
                "paper strip."
            ),
            "A logo, brand mark or single capital letter is drawn on clothing, a badge, a screen or a device.",
            (
                "No complete word or number can be read, but rows of scribbles clearly imitating lines of handwriting "
                "fill a page or screen."
            ),
            (
                "A page or screen shows a few short dashes arranged like a paragraph, suggesting text without any "
                "letter shapes."
            ),
            (
                "Symbols that are not writing but carry a conventional meaning appear, such as a plus sign, a "
                "currency sign or a percent sign."
            ),
            (
                "One or two isolated marks on a small item, such as a badge or a key, resemble a letter or digit when "
                "examined closely."
            ),
            (
                "A chart or interface drawing includes axis tick marks or a row of rating stars that could be "
                "mistaken for characters at thumbnail size."
            ),
            (
                "Screens and papers carry only pictorial content, such as a line graph, a pie chart or simple icons, "
                "with one check mark or arrow."
            ),
            (
                "Every screen, page, badge and sign shows only plain shapes, lines or pictures, and no mark anywhere "
                "resembles a letter, digit or written symbol."
            ),
            (
                "Surfaces that would normally carry text, such as an identity badge or a document, are drawn as solid "
                "colour blocks or left empty."
            ),
            (
                "Text-bearing surfaces such as a screen and a badge are each filled with one recognisable picture, so "
                "no viewer would wonder what they say."
            ),
            (
                "Even at high magnification, the interior detail lines on clothing, hair and props form no accidental "
                "letter shapes."
            ),
            (
                "The image is wordless and symbol-free at any magnification: empty surfaces, pictorial props only, "
                "and no stray mark that could be read as a character."
            ),
        ),
    ),
]
