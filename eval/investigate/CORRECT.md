# What counts as correct

Written on 30 December 2026, before the labels and before any model saw these 20 incidents. The labeller is a model (Claude), the same one that then wrote the investigator. So the labels are not independent. They are committed first so that they cannot be bent to fit an answer.

The incidents are in `picked.json` (rule in `pick.py`). The SLA pages are the visible text fetched on the same day, in `sla/`.

## 1. Windows (all 20 incidents)

The rules of `eval/LABELLING.md` hold: the vendor's own sentences say customers were affected, and give a clock time for the start and for the end. Three points it leaves open, settled here:

- A stated peak inside a longer window is a smaller window, so it is listed.
- When the text gives one start and says one part recovered at one time and another part at a later time, both windows are listed.
- When the text gives two different ends for the same effect, those windows go under `either`. They count neither as found nor as unsupported.

A window is found only when its start and its end both match a label to the minute. An accepted window that is in neither list is unsupported.

## 2. Scope questions (CHECK_SCOPE)

One question for each component that the registry does not map, in the picked incidents of a vendor whose SLA is pinned. Cloudflare has ten and one page answers all of them, so only the first four by `sha256("investigate:" + name)` are asked. Vercel has two and both are asked.

A sentence is `useful` when a person needs it to decide whether the component is inside the SLA: it says what the covered service is, or what is left out. A sentence is `related` when it is about scope but settles nothing for this component, such as who counts as a customer. Any other sentence is `wrong`.

A question is answered when at least one useful sentence is handed over. Whether the component really is covered is not scored. The page does not settle it, which is why a person is asked.

The plain-code baseline for the same question: search the SLA page for the component's name.

## 3. Placing an incident (PLACE_INCIDENT)

One question for each picked incident with no component in the feed, for a vendor whose SLA is pinned: seven. The label is the product the vendor's words say was affected, out of the names in the registry, or none. An accepted name that is not in `right` is wrong. When `right` is empty, the correct result is that nothing is accepted. A product that is only mentioned, and was not the thing that failed, is wrong.

For incidents that can be placed, the label also lists the SLA sentences a person needs next to the product.

## 4. Doubts (CHECK_CAUSE)

Asked about the first four picked incidents, in the order of the pick rule, of a vendor whose SLA is pinned, and about every other such incident whose label says there is a doubt, because a set with no doubt in it would only measure false alarms. The label says whether the vendor's words blame an outside party, and whether they limit the incident to free plans. A doubt that is raised with a true quote and is not in the label is a false alarm. The one-shot reader answers the same two questions, so the two are compared.
