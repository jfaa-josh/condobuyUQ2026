// The deck sections, in deck order (one module each in this folder: its schema, editors and preview). Adding a
// section = a new sNN_<id>.js exporting sectionNN() + one entry here; which PAGE shows it is layout.js's job.

import { section01 } from "./s01_scenario.js";
import { section01b } from "./s01b_property.js";
import { section02 } from "./s02_forecast_models.js";
import { section03 } from "./s03_derived_latents.js";
import { section04 } from "./s04_acquisition.js";
import { section05 } from "./s05_financing.js";
import { section06 } from "./s06_carrying_costs.js";
import { section07 } from "./s07_rental_operations.js";
import { section08 } from "./s08_personal_use.js";
import { section09 } from "./s09_taxes.js";
import { section10 } from "./s10_rent_reference.js";
import { section11 } from "./s11_capital_markets.js";
import { section12 } from "./s12_exit.js";
import { section13 } from "./s13_run.js";

export function allSections() {
  return [section01(), section01b(), section02(), section03(), section04(), section05(), section06(), section07(), section08(),
    section09(), section10(), section11(), section12(), section13()];
}
