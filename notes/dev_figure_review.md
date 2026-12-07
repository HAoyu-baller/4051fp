# Development figure review

Reviewed by Codex through rendered PNG inspection on 23 November 2026. This is an automated-assistant visual check, not a statement of team or instructor approval.

- `outputs/dev-figures/figure1_success.png`: both panels are fully visible, labels and Wilson intervals are legible, and the displayed counts match the verified development analysis: first attempt 2/10 in A/B/C; final 2/10, 4/10, 3/10. Marginal Wilson intervals are not paired difference intervals.
- `figure2_outcomes.png`: all ten manifest-order columns and all three rows are present. Textual 0/1 values accompany color. A succeeds on tasks 3 and 8; B on 2, 3, 7, 8; C on 3, 8, 10. This is descriptive development evidence.
- `figure3_costs.png`: the three independent axes show measured calls, input tokens, and output tokens with explicit units. Calls are 526, 444, 524; token labels are rounded display values, with exact data preserved in `source_data`. No GPU-time allocation to conditions is implied.

All three figures prominently say DEVELOPMENT and n = 10 paired tasks. No label or uncertainty bar is clipped in the inspected exports. PNGs are 300 dpi; vector PDF/SVG and source tables are retained. Final held-out figures require a separate review after complete evaluation.
