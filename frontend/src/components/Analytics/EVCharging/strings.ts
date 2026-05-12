// T11: Frozen UI strings for the EV Charging dashboard (spec § "Frozen UI strings").
//
// Every user-visible label that downstream components render MUST be sourced
// from this module — never inlined. REQ-17 pins these byte-exact in
// `strings.test.ts` (T17) and downstream component tests (T12–T16). Any copy
// edit MUST update both this module AND the asserting tests in the same diff
// per REQ-17 acceptance.

// --- Tab labels (`/analytics`) ---
export const TAB_LABEL_AI = "AI"
export const TAB_LABEL_EV_CHARGING = "EV Charging"

// --- KPI tile labels (EV Charging tab) ---
export const KPI_LABEL_TOTAL_STATIONS = "Total Stations"
export const KPI_LABEL_TOTAL_CONNECTORS = "Total Connectors"
export const KPI_LABEL_AVAILABLE_NOW = "Available Now"
export const KPI_LABEL_AC_DC_MIX = "AC / DC Mix"
export const KPI_LABEL_FASTEST_CHARGER = "Fastest Charger"

// --- Section headings (EV Charging tab) ---
export const SECTION_STATIONS_MAP = "Stations Map"
export const SECTION_STATIONS = "Stations"
export const SECTION_CHARGING_BY_OPERATOR = "Charging by Operator"
export const SECTION_CHARGING_BY_MUNICIPALITY = "Charging by Municipality"
export const SECTION_AC_VS_DC = "AC vs DC"
export const SECTION_CONNECTOR_TYPES = "Connector Types"

// --- Table column headers (Stations table) ---
export const COLUMN_OPERATOR = "Operator"
export const COLUMN_STATION = "Station"
export const COLUMN_MUNICIPALITY = "Municipality"
export const COLUMN_COUNTY = "County"
export const COLUMN_CONNECTORS = "Connectors"
export const COLUMN_MAX_POWER = "Max Power"
export const COLUMN_STATUS = "Status"

// --- Filter labels (FilterModal on the Stations table) ---
export const FILTER_OPERATOR = "Operator"
export const FILTER_MUNICIPALITY = "Municipality"
export const FILTER_COUNTY = "County"
export const FILTER_CONNECTOR_TYPE = "Connector Type"
export const FILTER_CURRENT_TYPE = "Current Type"
export const FILTER_STATUS = "Status"

// --- Station-detail drawer headings ---
export const DRAWER_CONNECTORS = "Connectors"
export const DRAWER_RECENT_STATUS = "Recent Status"
