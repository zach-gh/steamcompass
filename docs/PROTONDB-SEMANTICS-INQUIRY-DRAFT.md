# Unsent ProtonDB semantic inquiry

Draft for maintainer review. Not sent; no correspondence authorization is inferred.

Subject: Historical export questionnaire semantics and applicability

Hello ProtonDB team,

SteamCompass is an independent noncommercial local library tool. Its report cache remains disabled for ordinary real-data use while we qualify historical interpretation and ODbL/DbCL obligations. We found the English questionnaire text in your translation repository at2019-12-09 (`8cc9356`) and2022-02-18 (`097ee5b`), alongside the pinned export transition notes at`beb7660`.

Could you point us to immutable source/schema documentation or clarify:

1. For the2019 and2022 export generations separately, do `installs`, `opens`, `startsPlay`, `verdict` and `verdictOob` directly serialize the corresponding English questions? What exact wire values represent yes, no, skipped and unavailable?
2. What conditional branches omit each question? In particular, how do installation/menu/gameplay failures, native execution, tinker classification and `triedOob` affect later verdicts and untinkered verdicts? Should missing responses always remain unknown?
3. The older verdict asks about an enjoyable Linux/Proton experience; the2022 wording refers to the contributor's configured Linux experience. Which release/date/contract intervals used each wording, including the October2019 transition preceding the oldest English file we inspected? Were any meanings or answer encodings changed while retaining field names?
4. Is an affirmative verdict limited to subjective typical-player enjoyment, with no implied flawlessness, severity, hardware guarantee or official tier? Are there other generation-specific qualifications needed to present that statement conservatively?
5. What documents establish the allowed native/Proton/variant/explicit-version combinations and the historical field-to-export mapping without retaining free text or reporter identifiers?

We intend to display narrowly scoped reported observations and uncertainty, preserving occurrences and supplementary distinct-content counts without claiming independent reporters or performance probabilities. We will keep context-only generations context-only until their outcome contract is established.

Thank you.

## Focused 2022 follow-up — unsent, 2026-12-03

The maintainer accepts upstream question wording as authority for the proposed narrow meanings. The useful supported population may be the February2022 variant generation alone; legacy generations may remain context-only with exact accounting. We do not need all historical questionnaire branches to qualify a useful subset.

Precise remaining questions: within the 2022 variant population, what exact serialized `Binary` values map to explicit yes/no for `installs`, `opens`, `startsPlay`, `verdict`, `verdictOob`? How are skipped, unknown and inapplicable answers represented? Which deployment/schema discriminator establishes this contract without timestamp guessing? Which native/early-failure/tinkering/`triedOob` branches permit each question, and are apparently contradictory progress answers valid on any branch? What revision intervals changed any answer/branch meaning? An immutable producer schema/branch implementation or authoritative public clarification would resolve these points. Configured enjoyment must not imply untinkered enjoyment. No need to ask for flawless/FPS/tier/severity conversions; none is proposed. No message sent.

## Independent interpretation disposition — still unsent

The later preflight authorization permits a deliberately restricted independent inference using wording, documented structure, observed categories and explicit positive prerequisites. The questions above describe residual uncertainty; receiving a producer reply is not a categorical development/semantic-acceptance prerequisite. See [the independently inferred method](https://github.com/zach-gh/steamcompass/blob/16c24b5b58f112c14c8fc60b8d2116f0a2f8bae0/docs/PROTONDB-RESTRICTED-INTERPRETATION.md). Any response becomes a documented versioned review input. No correspondence was sent.
