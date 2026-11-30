"""
Incentive Logic Documentation Generator
Generates comprehensive, professional documentation files detailing all conditions,
formulas, eligibility criteria, and rate hierarchies applied in each incentive scheme.
"""

from typing import Tuple

def get_prerna_dhoom_logic_text() -> str:
    return """================================================================================
                    V-MART RETAIL LIMITED - INCENTIVE SCHEME LOGIC
                           SCHEME: PRERNA & DHOOM
================================================================================

1. SCHEME OVERVIEW & OBJECTIVE
--------------------------------------------------------------------------------
- PRERNA: Performance incentive scheme applicable to Non-South retail store employees
  (North, East, UP, Bihar, etc.).
- DHOOM: Performance incentive scheme applicable to South Zone retail store employees.
- Purpose: Reward retail staff for achieving and exceeding monthly sales targets,
  maintaining operational excellence, and driving floor productivity.

2. EMPLOYEE ELIGIBILITY & ATTENDANCE CONDITIONS
--------------------------------------------------------------------------------
A. Minimum Paid Days (Attendance Criterion):
   - Full-Time (FT) Employees : Minimum 20 Paid Days required in the incentive month.
   - Part-Time (PT) Employees : Minimum 10 Paid Days required in the incentive month.
   - Below minimum paid days   : REJECTED ("Insufficient paid days").

B. Employment Status & Exit Conditions:
   - Active Employees         : Eligible.
   - Notice Period Employees  : Eligible if working during the full incentive month.
   - Same-Month Exit          : Employees who leave on or before the last day of the
                                incentive month are NOT ELIGIBLE.
   - Post-Month Exit          : Employees who exit in subsequent months remain eligible
                                for the earned incentive of the evaluated month.

C. Joining Cutoff Date:
   - Default Cutoff Date      : 11th day of the incentive month.
   - Joined After Cutoff      : NOT ELIGIBLE ("Joined after cutoff date").
   - Same-Month Joinees       : NOT ELIGIBLE by default.

D. NAPS to PT Continuation Exemption:
   - Employees transitioning from National Apprenticeship Promotion Scheme (NAPS)
     to Part-Time (PT) within the same month are treated as continuous employment.
   - Same-month joining and same-month exit rejections are explicitly waived.
   - Payout is calculated and disbursed against the new active employee code.

E. Designation & Work Type Eligibility:
   - Employee designation must exist in the approved Scheme Rules matrix.
   - Part-Time (PT) Calculation Factor: Exactly 50% of the applicable base incentive.

3. PRERNA INCENTIVE CALCULATION LOGIC (NON-SOUTH ZONES)
--------------------------------------------------------------------------------
A. Role Categories:
   1. Store Target Roles (Store Manager, Assistant Store Manager, Floor Manager):
      - Measured against overall store performance.
      - Achievement % = (Store Net Sales / Store Target) * 100.
      - Minimum Qualification: Store Achievement >= 100%. Below 100% -> NOT ELIGIBLE.
      - Base incentive looked up from PRERNA matrix based on Designation and Grade.

   2. Group Alias (GA) Roles (Customer Service Associates, FMCG Purchaser, etc.):
      - GA assignment must be mapped in the Monthly GA Assignment file.
      - Minimum GA Target : ₹75,000 threshold. If Target < ₹75,000 -> NOT ELIGIBLE.
      - GA Achievement %  : (GA Net Sales / GA Target) * 100.
      - Minimum Qualification: GA Achievement >= 100%. Below 100% -> NOT ELIGIBLE.
      - Base incentive determined by approved PRERNA slab for GA role.

B. New Store Opening (NSO) Condition:
   - Identified via Monthly NSO status or store opening within the evaluated month.
   - Minimum Operating Days: Store must operate for >= 7 days in the month.
   - If operating days < 7 -> NOT ELIGIBLE.
   - If qualified, applicable NSO factor is applied to base incentive.

4. DHOOM INCENTIVE CALCULATION LOGIC (SOUTH ZONE)
--------------------------------------------------------------------------------
A. Store Sales & Target Data:
   - Sourced from verified SOUTH Sales Performance records.
   - Store Achievement % = (SOUTH Net Sales / Target) * 100.
   - Minimum Qualification: Store Achievement >= 100%. Below 100% -> NOT ELIGIBLE.

B. Achievement Bands:
   - 100% Band : 100.00% <= Store Achievement < 110.00%.
   - 110% Band : Store Achievement >= 110.00%.
   - NSO Stores: Always evaluated under the 100% Band regardless of higher % achieved.

C. Store Grade & Slab Lookup:
   - Store Grade (A, B, C, D) mapped from Store Master.
   - NSO Store Grade: Defaults to Grade 'A' unless specific grade override is configured.
   - Base Payout: Looked up from DHOOM Slab Matrix by:
     [Incentive Category / Designation] + [Store Grade] + [Achievement Band].
   - If no slab is configured for the combination -> NOT ELIGIBLE.

D. Part-Time & NSO Modifiers:
   - Part-Time (PT) employees receive 50% of the base DHOOM slab amount.
   - NSO operating days must be >= 7 days.

5. SUMMARY TABLE OF REJECTION REASONS
--------------------------------------------------------------------------------
- "FT paid days < 20"           : Full-time staff worked fewer than 20 days.
- "PT paid days < 10"           : Part-time staff worked fewer than 10 days.
- "Left in incentive month"     : Exit date falls inside the incentive month.
- "Joined after cutoff"         : Date of joining after the 11th of the month.
- "Store target < 100%"         : Store achieved less than 100% of target.
- "GA target < 75000"           : GA sales target below minimum threshold.
- "GA target < 100%"            : GA achieved less than 100% of target.
- "NSO days < 7"                : New store operated for less than 7 days.
- "Designation not covered"     : Role not mapped to PRERNA/DHOOM scheme matrix.
================================================================================
"""


def get_1click_logic_text() -> str:
    return """================================================================================
                    V-MART RETAIL LIMITED - INCENTIVE SCHEME LOGIC
                           SCHEME: 1CLICK (OMNI-CHANNEL)
================================================================================

1. SCHEME OVERVIEW & OBJECTIVE
--------------------------------------------------------------------------------
- Purpose: Incentivize retail store employees and regional leadership for driving
  online order fulfillment, Home Delivery (HD), Store Order Hours (SOH), and
  Omni-channel customer order processing.
- Coverage: Active retail staff including Regional Managers (RM), Store Managers (SM),
  Assistant Store Managers (ASM), and Customer Service Associates (CSA).

2. DATA SOURCES & MATCHING HIERARCHY
--------------------------------------------------------------------------------
- HRIS Employee Master      : Employee identification, designation, store, active status.
- Omni Order Log            : Detailed orders processed, delivery status, SOH/SSF type.
- Store Monthly Targets     : Store-level online sales and order fulfillment targets.
- Store Master              : Mapping of site codes, stores, regions, and zones.

3. EMPLOYEE ELIGIBILITY CONDITIONS
--------------------------------------------------------------------------------
A. Employment Status:
   - Active and Notice Period employees are eligible.
   - Terminated / Inactive employees before the evaluation period are excluded.

B. Store Target Qualification:
   - Store must exist in Store Master and have a valid Monthly Target > 0.
   - Store Achievement % = (Delivered Net Sale / Monthly Target) * 100.
   - Qualification Threshold: Store must achieve the minimum slab threshold
     (Default >= 80% to 100% depending on active slab configuration).

C. Order Fulfillment Quality:
   - SOH Orders (Stock On Hand) vs SSF Orders (Store Stock Fulfillment).
   - Only successfully delivered orders (Net Delivered HD Orders) are credited.
   - Cancelled, returned, or unfulfilled orders are deducted from total counts.

4. RATE TIERS & DESIGNATION GROUPING
--------------------------------------------------------------------------------
A. Store Level Roles (SM, ASM, CSA):
   - Group SM   : Store Manager
   - Group ASM  : Assistant Store Manager / Department Manager
   - Group CSA  : Customer Service Associate / Floor Staff

   Default Store Slabs (Rate per Delivered Order):
   +-----------------------+----------+----------+----------+
   | Achievement Band      | SM Rate  | ASM Rate | CSA Pool |
   +-----------------------+----------+----------+----------+
   | 80.00% to 89.99%      | ₹ 3.00   | ₹ 2.00   | ₹ 5.00   |
   | 90.00% to 99.99%      | ₹ 5.00   | ₹ 3.50   | ₹ 7.50   |
   | 100.00% to 119.99%    | ₹ 7.00   | ₹ 5.00   | ₹ 10.00  |
   | 120.00% and above     | ₹ 10.00  | ₹ 7.00   | ₹ 14.00  |
   +-----------------------+----------+----------+----------+

B. Regional Manager (RM) Tier:
   - Regional Achievement % = (Total Regional Delivered Sales / Total Regional Target) * 100.
   - Regional Orders        = Sum of all qualifying delivered orders across region.

   Default RM Slabs (Rate per Qualifying Regional Order):
   +-----------------------+----------+
   | Achievement Band      | RM Rate  |
   +-----------------------+----------+
   | 90.00% to 99.99%      | ₹ 0.75   |
   | 100.00% to 109.99%    | ₹ 1.00   |
   | 110.00% to 119.99%    | ₹ 1.50   |
   | 120.00% and above     | ₹ 2.00   |
   +-----------------------+----------+

5. CALCULATION FORMULAS & MODIFIERS
--------------------------------------------------------------------------------
A. Base Eligible Incentive:
   - Eligible Amount = Qualifying Orders * Applicable Slab Rate.

B. Participation Multiplier:
   - For employees joining or exiting mid-month, incentive is prorated based on
     actual active days worked in the month:
     Participation % = Active Days / Days in Month.
     Payable Amount = Eligible Amount * Participation %.

C. Penalties & Deductions:
   - SLA breaches or high order cancellation rates (> 5%) incur configured deductions.
   - Final Payable Amount = MAX(0, Eligible Amount - Deductions).
================================================================================
"""


def get_1click_app_logic_text() -> str:
    return """================================================================================
                    V-MART RETAIL LIMITED - INCENTIVE SCHEME LOGIC
                        SCHEME: 1CLICKAPP (APP INSTALLS)
================================================================================

1. SCHEME OVERVIEW & OBJECTIVE
--------------------------------------------------------------------------------
- Purpose: Drive digital customer adoption by rewarding store staff and regional
  leadership for verified V-Mart Mobile App customer downloads and registrations.
- Coverage: Customer Service Associates (CSA), Store Managers (SM), Assistant
  Store Managers (ASM), and Regional Managers (RM).

2. VERIFIED INSTALL DATA METRICS
--------------------------------------------------------------------------------
From the Store App Install tracking system, only verified high-quality installs are
credited:
- Gross Installs                   : Total registered customer app downloads.
- Active Devices                   : Devices with app retained and active.
- Uninstall < 10 Days              : Disqualified / fraudulent quick uninstalls.
- Incentive Eligible Devices (Net) : Verified installs qualifying for payout.

3. QUALIFICATION & ACHIEVEMENT TIERS
--------------------------------------------------------------------------------
A. Store Level Evaluation:
   - Store Achievement % = (Incentive Eligible Installs / Store Target) * 100.
   - Minimum Qualification: Store must achieve >= 80% of assigned install target.

B. Regional Level Evaluation (for RM):
   - Regional Installs    = Sum of verified installs across all regional stores.
   - Regional Target      = Sum of install targets across all regional stores.
   - Regional Ach %       = (Regional Installs / Regional Target) * 100.
   - Minimum Qualification: Regional Achievement >= 90%.

4. CONFIGURABLE SLABS & RATE STRUCTURE
--------------------------------------------------------------------------------
Default Payout per Verified Incentive Eligible Install:
+-----------------------+----------+----------+----------+----------+
| Achievement Band      | CSA Rate | ASM Rate | SM Rate  | RM Rate  |
+-----------------------+----------+----------+----------+----------+
| Below 80.00%          | ₹ 0.00   | ₹ 0.00   | ₹ 0.00   | ₹ 0.00   |
| 80.00% to 99.99%      | ₹ 3.00   | ₹ 1.00   | ₹ 1.50   | ₹ 0.50   |
| 100.00% to 119.99%    | ₹ 5.00   | ₹ 2.00   | ₹ 3.00   | ₹ 0.75   |
| 120.00% and above     | ₹ 7.00   | ₹ 3.00   | ₹ 4.50   | ₹ 1.00   |
+-----------------------+----------+----------+----------+----------+

5. DISTRIBUTION & PAYOUT RULES
--------------------------------------------------------------------------------
A. CSA Allocation:
   - Paid directly based on individual salesperson referral tag, or pooled equally
     among eligible active floor associates present during the target period.

B. Management Overrides:
   - SM & ASM receive override rates multiplied by verified store install count.
   - RM receives regional override rate multiplied by total regional install count.

C. Disqualification Criteria:
   - Stores with uninstallation rates exceeding 25% within 10 days are flagged.
   - Employees not active in HRIS on calculation date are disqualified.
   - Payable Amount = Round(Qualifying Installs * Slab Rate, 2).
================================================================================
"""


def get_snapup_logic_text() -> str:
    return """================================================================================
                    V-MART RETAIL LIMITED - INCENTIVE SCHEME LOGIC
                   SCHEME: SNAPUP (SMARTWATCHES & ACCESSORIES)
================================================================================

1. SCHEME OVERVIEW & OBJECTIVE
--------------------------------------------------------------------------------
- Purpose: Accelerate sales of high-margin SnapUp smartwatches, wearables, and audio
  products across all retail stores.
- Payout Model: Direct unit-based cash incentives per piece sold, distributed across
  the complete store-to-zone leadership hierarchy.

2. SALES TRANSACTION VERIFICATION
--------------------------------------------------------------------------------
- Sourced from SnapUp POS billing transaction files.
- Each sale is mapped to:
  * Salesperson Employee Code (from Bill Salesperson No / ID).
  * Product Article Code, Item Code, and Barcode.
  * Realized Retail Selling Price (RSP) and Net Sales Amount.
- Returns and cancellations (negative billing entries) are strictly netted against
  gross sales to calculate true Net Sold Quantity.

3. RATE CARD CONFIGURATION (PER PIECE PAYOUT)
--------------------------------------------------------------------------------
Incentives are defined per article category and validated against Selling Price (SP)
brackets [min_sp, max_sp]:

Typical Hierarchy Payout per Sold Unit:
+-------------------+-----------------+----------+---------+---------+----------+----------+
| Category          | SP Range (₹)    | Assoc.   | SM Rate | RM Rate | ROM Rate | ZBH Rate |
+-------------------+-----------------+----------+---------+---------+----------+----------+
| Smartwatch T1     | 1,299 - 1,799   | ₹ 75.00  | ₹ 15.00 | ₹ 8.00  | ₹ 5.00   | ₹ 3.00   |
| Smartwatch T2     | 1,800 - 2,499   | ₹ 100.00 | ₹ 20.00 | ₹ 10.00 | ₹ 7.00   | ₹ 4.00   |
| Smartwatch T3     | 2,500 and above | ₹ 150.00 | ₹ 30.00 | ₹ 15.00 | ₹ 10.00  | ₹ 5.00   |
| Audio / Earbuds   | 799 - 1,499     | ₹ 40.00  | ₹ 10.00 | ₹ 5.00  | ₹ 3.00   | ₹ 2.00   |
| Combos / Specials | Bundled RSP     | ₹ 120.00 | ₹ 25.00 | ₹ 12.00 | ₹ 8.00   | ₹ 4.00   |
+-------------------+-----------------+----------+---------+---------+----------+----------+

4. MULTI-TIER HIERARCHY DISTRIBUTION
--------------------------------------------------------------------------------
For every verified unit sold in a store:
1. Associate / Salesperson  : Receives the Associate Rate directly based on their
                              individual billing code.
2. Store Manager (SM)       : Receives the SM Rate for every unit sold in their store.
3. Regional Manager (RM)    : Receives the RM Rate for every unit sold in their region.
4. Regional Ops Mgr (ROM)   : Receives the ROM Rate for every unit sold in their territory.
5. Zonal Business Head (ZBH): Receives the ZBH Rate for every unit sold across the zone.

5. STORE TARGET & ACHIEVEMENT MULTIPLIERS (OPTIONAL ACCELERATOR)
--------------------------------------------------------------------------------
- Where monthly store targets are assigned:
  * Store Achievement % = (Store SnapUp Net Sales / Store Target) * 100.
  * Achiever Accelerator: Stores achieving >= 120% target receive a 1.2x booster
    on store management overrides.
  * Sub-threshold: Stores achieving < 70% target may have management overrides withheld.

6. FINAL DISBURSEMENT & AUDIT CHECKS
--------------------------------------------------------------------------------
- Employee must be actively registered in HRIS employee master.
- Salesperson code must match a valid active retail associate.
- Payable Amount = SUM(Sold Units * Category Unit Rate) - Returns Adjustments.
================================================================================
"""


def get_logic_file_bundle(scheme_name: str) -> Tuple[str, bytes, str]:
    """
    Returns (file_name, file_bytes, mime_type) for the requested scheme logic.
    scheme_name: One of 'PRERNA_DHOOM', '1CLICK', '1CLICKAPP', 'SNAPUP'
    """
    s = str(scheme_name).upper().strip()
    if "PRERNA" in s or "DHOOM" in s:
        content = get_prerna_dhoom_logic_text()
        return "PRERNA_DHOOM_Incentive_Logic.txt", content.encode("utf-8"), "text/plain"
    elif "1CLICKAPP" in s or "APP" in s:
        content = get_1click_app_logic_text()
        return "1ClickApp_Incentive_Logic.txt", content.encode("utf-8"), "text/plain"
    elif "1CLICK" in s:
        content = get_1click_logic_text()
        return "1Click_Incentive_Logic.txt", content.encode("utf-8"), "text/plain"
    elif "SNAP" in s:
        content = get_snapup_logic_text()
        return "SnapUp_Incentive_Logic.txt", content.encode("utf-8"), "text/plain"
    else:
        content = get_prerna_dhoom_logic_text()
        return "Incentive_Logic.txt", content.encode("utf-8"), "text/plain"

