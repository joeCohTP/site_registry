
<!-- START doctoc generated TOC please keep comment here to allow auto update -->

<!-- DON'T EDIT THIS SECTION, INSTEAD RE-RUN doctoc TO UPDATE -->

**Table of Contents**  *generated with [DocToc](https://github.com/thlorenz/doctoc)*

- [Commercial Site Dynamic Pricing Readiness Scorecard](#commercial-site-dynamic-pricing-readiness-scorecard)
  - [Scoring Checklist](#scoring-checklist)
  - [Final Score](#final-score)

<!-- END doctoc generated TOC please keep comment here to allow auto update -->

# Commercial Site Dynamic Pricing Readiness Scorecard

This document outlines a 10-part scoring system to evaluate the readiness of a commercial parking site for the implementation of a dynamic pricing strategy. Each criterion is scored on a scale of 1 to 10, where 1 indicates poor suitability and 10 indicates excellent suitability. The total score (out of 100) provides a standardized measure of a site's potential for a successful dynamic pricing launch.

---

### Scoring Checklist

**Site Name:** _________________________
**Evaluation Date:** _________________________
**Evaluator:** _________________________

---

**1. Data Availability & Quality (Score: __/10)**

* **Description:** Assesses the completeness, accuracy, and historical depth of transaction data. High-quality data is the foundation of any ML model.
* **What to look for:**
  * At least 12-18 months of clean, consistent transaction history.
  * Minimal data gaps, corruption, or missing fields (e.g., entry/exit times, amount paid).
  * Consistent site identifiers and transaction types.
* **Scoring:**
  * **1-3:** Significant gaps, inconsistencies, or less than 6 months of data.
  * **4-6:** Some data cleaning required, 6-12 months of usable data.
  * **7-8:** Generally clean data with over 12 months of history.
  * **9-10:** Pristine, well-structured data for 18+ months.

**2. Revenue Consistency & Trend (Score: __/10)**

* **Description:** Evaluates the stability and predictability of revenue streams. A site with erratic, unexplainable revenue swings is a poor candidate.
* **What to look for:**
  * A stable or positive revenue trend over the last 12 months.
  * Predictable seasonality (e.g., higher revenue in summer, lower in winter).
  * Absence of prolonged, unexplained revenue drops.
* **Scoring:**
  * **1-3:** Highly volatile or declining revenue with no clear cause.
  * **4-6:** Stable but flat revenue; some unpredictable fluctuations.
  * **7-8:** Stable revenue with predictable seasonal patterns and modest growth.
  * **9-10:** Strong, consistent upward revenue trend.

**3. Demand (Transaction Volume) Consistency & Trend (Score: __/10)**

* **Description:** Measures the stability and patterns in customer demand (i.e., transaction volume).
* **What to look for:**
  * Clear daily, weekly, and seasonal demand patterns.
  * A stable or growing number of transactions over time.
  * Demand fluctuations that can be correlated with known factors (e.g., holidays, local events).
* **Scoring:**
  * **1-3:** Erratic, unpredictable transaction volume.
  * **4-6:** Flat transaction volume with some identifiable patterns.
  * **7-8:** Healthy volume with clear, repeating patterns and stable growth.
  * **9-10:** High and growing transaction volume with very strong, predictable patterns.

**4. Average Length of Stay (ALOS) Consistency (Score: __/10)**

* **Description:** Examines the consistency of how long customers park. Highly variable parking durations can make demand forecasting difficult.
* **What to look for:**
  * A stable average length of stay (ALOS) with a predictable distribution.
  * Different but consistent ALOS patterns for weekdays vs. weekends.
* **Scoring:**
  * **1-3:** Extremely wide and unpredictable distribution of stay durations.
  * **4-6:** ALOS is somewhat stable but has significant, unexplained variance.
  * **7-8:** ALOS is consistent with clear patterns for different times of the week.
  * **9-10:** Very tight and predictable ALOS distribution.

**5. Points of Interest (POI) & Demand Drivers (Score: __/10)**

* **Description:** Assesses the proximity and influence of local attractions that generate parking demand.
* **What to look for:**
  * Proximity to significant demand generators like restaurants, retail centers, hotels, offices, or tourist attractions.
  * A diverse mix of POIs that generate demand at different times of the day and week.
* **Scoring:**
  * **1-3:** Isolated location with no significant POIs nearby.
  * **4-6:** Near a few minor POIs with limited demand impact.
  * **7-8:** Located near several strong, consistent demand drivers.
  * **9-10:** Epicenter of high-demand activity with multiple, diverse POIs.

**6. Event-Driven Demand Influence (Score: __/10)**

* **Description:** Evaluates the impact of local events (concerts, sports, festivals) on parking demand. Sites with event sensitivity are prime candidates for dynamic pricing.
* **What to look for:**
  * Clear, measurable spikes in demand and revenue that correlate with event schedules.
  * Proximity to stadiums, convention centers, or event venues.
* **Scoring:**
  * **1-3:** No discernible impact from local events.
  * **4-6:** Minor, inconsistent demand lifts during large city-wide events.
  * **7-8:** Regular, predictable demand spikes from a nearby venue.
  * **9-10:** Major demand is driven by frequent, high-attendance events at an adjacent venue.

**7. Competitive Landscape (Score: __/10)**

* **Description:** Analyzes the local competition. A moderate level of competition can make dynamic pricing more effective.
* **What to look for:**
  * Presence of other paid parking options nearby.
  * Competitors who already use some form of variable or event-based pricing.
  * An environment where our pricing can influence customer choice.
* **Scoring:**
  * **1-3:** No competition (monopoly) or overwhelming, low-cost competition (e.g., free street parking).
  * **4-6:** One or two competitors with static pricing.
  * **7-8:** A healthy competitive environment with several paid options.
  * **9-10:** A highly competitive market where strategic pricing can capture significant market share.

**8. Price Elasticity Potential (Score: __/10)**

* **Description:** Estimates the sensitivity of demand to price changes. The ideal site has a moderate elasticity where price increases don't completely eliminate demand.
* **What to look for:**
  * Historical evidence that changes in price (e.g., past rate increases) have correlated with changes in demand.
  * A customer base that is not purely budget-driven (e.g., business travelers, event-goers).
* **Scoring:**
  * **1-3:** Demand appears perfectly inelastic (price changes have no effect) or perfectly elastic (any price increase kills demand).
  * **4-6:** Elasticity is unknown or difficult to measure from historical data.
  * **7-8:** Historical data suggests a moderate level of price sensitivity.
  * **9-10:** Clear evidence of price elasticity where demand responds predictably to price adjustments.

**9. Operational & Technical Readiness (Score: __/10)**

* **Description:** Assesses the technical infrastructure and operational capability to support dynamic pricing.
* **What to look for:**
  * Reliable, connected PARCS equipment that can accept remote price updates.
  * Local staff are aware of and prepared for a dynamic pricing environment.
  * Clear and reliable data transmission from the site to central servers.
* **Scoring:**
  * **1-3:** Outdated or offline equipment; operational resistance.
  * **4-6:** Equipment requires upgrades or manual intervention for price changes.
  * **7-8:** System is technically capable, and operations are supportive.
  * **9-10:** Modern, fully-automated PARCS with enthusiastic operational support.

**10. Strategic Value & Upside Potential (Score: __/10)**

* **Description:** A qualitative assessment of the site's overall strategic importance and potential revenue lift from dynamic pricing.
* **What to look for:**
  * High-volume, high-revenue, or high-profile location.
  * Significant untapped pricing power (e.g., underpriced relative to competitors or demand).
  * Opportunity to set a competitive benchmark in a new market.
* **Scoring:**
  * **1-3:** Low volume, low revenue site with limited growth potential.
  * **4-6:** Modest potential for revenue lift.
  * **7-8:** Significant and clear opportunity for revenue growth.
  * **9-10:** Flagship site with extremely high potential for revenue and strategic impact.

---

### Final Score

**Total Score: ___ / 100**

**Recommendation:**

* **0-40 (Reject):** Not a suitable candidate at this time.
* **41-60 (Re-evaluate):** Borderline candidate. Requires further analysis or data maturation.
* **61-80 (Approve):** Good candidate. Proceed with activation pipeline.
* **81-100 (Priority Approve):** Excellent candidate. Prioritize for immediate launch.

**Comments:**

---

---

---
