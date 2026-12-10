# Manufacturing Cost Extension

Adds cost analysis fields to **Manufacturing Orders** so you can track and compare **actual vs. standard** production costs.

## Dependencies

- `mrp_account_enterprise`

## Features

### New fields on Manufacturing Orders

| Field | Description |
|---|---|
| **Standard Material Cost Type** | Dropdown to choose how standard material cost is calculated |
| **Standard Material Cost** | Expected/standard material cost |
| **Standard Operation Cost** | Expected operation cost (from BOM routing) |
| **MRP's Components Cost** | Actual component cost (computed after MO is done) |
| **MRP's Operations Cost** | Actual operation cost (from work order time tracking) |
| **MRP's Cost** | Actual total (components + operations) |
| **MRP's Unit Cost** | Actual total cost divided by quantity produced |

### Computed fields on Bill of Materials

| Field | Description |
|---|---|
| **Material Cost** | Total component cost, computed recursively through child BOMs |
| **Operation Cost** | Total operation cost based on workcenter hourly rates and cycle times |

## How to Use

1. **Install** the module (requires `mrp_account_enterprise`).

2. **Set up your BOM** with components (and their standard prices) and routing operations (with workcenter hourly costs). The module auto-computes Material Cost and Operation Cost on the BOM.

3. **Create a Manufacturing Order** from the BOM.

4. **Choose a Standard Material Cost Type** on the MO (defaults to "BOM Cost"):
   - **BOM Cost** — uses the BOM's computed total material cost, scaled to MO quantity.
   - **BOM Quantity** — uses actual move unit costs but applies BOM-defined quantities (useful when consumed quantities differ from the BOM).
   - **BOM Price** — uses actual consumed quantities multiplied by each product's standard price.

5. **Complete the MO** (mark as Done). Actual cost fields are only computed once the MO reaches the `done` state:
   - Component cost comes from actual stock move values.
   - Operation cost comes from work order durations multiplied by workcenter hourly rates.

6. **Compare** standard vs. actual costs in the MO list view to identify variances.
