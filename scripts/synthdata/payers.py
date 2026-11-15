"""A fictional US payer landscape shared by both datasets.

Ten plans across the four US books of business. All plan and PBM names are
invented. Covered lives drive how much of each HCP's volume each plan gets.
"""

from .market import PlanSpec

US_PLANS = [
    PlanSpec("PL01", "Northstar Health Commercial", "Commercial", "ClearPath Rx", 4_200_000),
    PlanSpec("PL02", "Summitline PPO", "Commercial", "Apex Script Services", 3_600_000),
    PlanSpec("PL03", "Harbor Point Employer Plan", "Commercial", "Unity PBM", 2_500_000),
    PlanSpec("PL04", "Ridgeway Commercial HMO", "Commercial", "ClearPath Rx", 1_900_000),
    PlanSpec("PL05", "Northstar Medicare Advantage PD", "Medicare Part D", "ClearPath Rx", 3_000_000),
    PlanSpec("PL06", "Silverline Part D", "Medicare Part D", "Apex Script Services", 2_700_000),
    PlanSpec("PL07", "Evergreen Senior Rx", "Medicare Part D", "Unity PBM", 1_800_000),
    PlanSpec("PL08", "State Medicaid Fee-for-Service", "Medicaid", None, 2_200_000),
    PlanSpec("PL09", "Lakeside Medicaid Managed Care", "Medicaid", "Unity PBM", 1_600_000),
    PlanSpec("PL10", "Cash / Uninsured", "Cash", None, 900_000),
]
