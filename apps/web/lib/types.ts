/**
 * Types the web app works with.
 *
 * The shared core types mirror `packages/shared/src/index.ts`, which mirrors
 * `docs/schema.md`. They are duplicated here rather than imported because the shared package
 * has no build step yet and the repo README notes codegen as a TODO. When that lands, delete
 * the duplicated core types below and import them instead.
 *
 * The view model types further down have no equivalent in the schema. They are shapes the
 * screens need, assembled by the API from several tables plus the ML layer's output. They are
 * written here as a proposal for what the endpoints should return, so the application and data
 * tracks have something concrete to agree on.
 */

/* ------------------------------------------------------------------ shared core */

export type Sport = "football" | "table_tennis";
export type FootballTier = "pro" | "youth" | "diaspora";
export type UserRole = "coach" | "scout" | "federation" | "player" | "admin";
export type OrganizationType = "club" | "academy" | "national_team" | "federation";
export type DataSource = "api" | "scrape" | "coach_logged" | "self_submitted" | "import";
export type MeasurementConfidence = "measured" | "estimated";

export interface Player {
  id: string;
  fullName: string;
  knownAs?: string | null;
  dateOfBirth?: string | null;
  sex?: "male" | "female" | null;
  nationality: string[];
  isEgyptEligible: boolean;
  primarySport: Sport;
  tier?: FootballTier | null;
  position?: string | null;
  isMinor: boolean;
  status: "active" | "archived" | "merged";
}

export interface Organization {
  id: string;
  name: string;
  type: OrganizationType;
  sport?: Sport | null;
  country: string;
  /**
   * Not in the schema today. Federation oversight needs coverage by governorate and
   * `Organization` stores an ISO country code and nothing finer. Raised in
   * `docs/wireframes/README.md`. Optional here so the screens can be built while the data
   * track decides.
   */
  region?: string | null;
}

export interface Measurement {
  id: string;
  playerId: string;
  measuredAt: string;
  metric: string;
  value: number;
  unit: string;
  source: DataSource;
  confidence?: MeasurementConfidence | null;
}

export interface PerformanceEntry {
  id: string;
  playerId: string;
  sport: Sport;
  periodType: "match" | "session" | "tournament" | "season_aggregate";
  periodStart: string;
  periodEnd?: string | null;
  /** The competition or tournament, when known. */
  event?: string | null;
  metrics: Record<string, number>;
  schemaRef: string;
  source: DataSource;
  isValidated: boolean;
}

export interface Consent {
  id: string;
  playerId: string;
  purpose: "data_storage" | "analytics" | "scouting_visibility";
  granted: boolean;
  grantedBy: string;
  guardianName?: string | null;
  validFrom: string;
  validUntil?: string | null;
}

export interface SessionUser {
  id: string;
  fullName: string;
  email: string;
  role: UserRole;
  organizationId: string | null;
  organizationName: string | null;
  linkedPlayerId?: string | null;
}

/* ------------------------------------------------- view models, assembled by the API */

/** One row in the coach's squad table. Aggregates that must not be computed client side. */
/** A player's strongest skill against his own age and position group (the radar's numbers). */
export interface Strength {
  key: string;
  label: string;
  value: number;
  unit: string;
  percentile: number;
  comparedWith: number;
  population: string;
}

export interface SquadRow {
  player: Player;
  ageLabel: string;
  strength: Strength | null;
  matchesLast90Days: number;
  heightCm: number | null;
  daysSinceLastLog: number | null;
  /** Last six height readings, oldest first, for the sparkline. */
  heightTrend: number[];
  /** All height readings, not only the six above. */
  heightReadings: number;
  /** Height gained per year recently; null for adults and without two readings 180+ days apart. */
  growthCmPerYear: number | null;
  /**
   * How many more height readings the late-bloomer check needs before it can run on this
   * player; 0 when none. The API applies the detector's own rule (age range, minimum readings,
   * analytics consent), so the screen never restates it.
   */
  heightReadingsNeeded: number;
  flags: FlagSummary[];
  consentComplete: boolean;
}

export interface FlagSummary {
  type: "overlooked" | "breakout" | "fraud" | "duplicate" | "anomaly" | "consent";
  label: string;
  confidence?: number | null;
}

/** A forecast point. The band is what makes it honest, so it is not optional. */
export interface ForecastPoint {
  date: string;
  value: number;
  lower: number;
  upper: number;
}

export interface GrowthSeries {
  measured: { date: string; value: number }[];
  forecast: ForecastPoint[];
  /** The date the forecast was made from (today), not the last measurement. */
  forecastFrom?: string | null;
  /** Which model and how its band was checked, or why there is no forecast. */
  forecastNote?: string | null;
  /** Population reference band for this age and sex, drawn behind the player's line. */
  population: { date: string; p25: number; p50: number; p75: number }[];
  unit: string;
}

export interface Percentile {
  metric: string;
  label: string;
  value: number;
  unit: string;
  percentile: number;
  /** Stated population. A percentile without one is meaningless. */
  population: string;
  /** False for metrics where a lower number is better, such as sprint time. */
  higherIsBetter: boolean;
}

export interface MaturityEstimate {
  /** Negative means behind peers, which is the late bloomer signal. */
  offsetYears: number;
  predictedAdultHeightCm: number;
  errorCm: number;
  method: string;
}

/** One column of a performance table, as the sport module names it. */
export interface MetricColumn {
  key: string;
  label: string;
  unit: string | null;
}

/** A summary statistic the sport module defines, pooled over the player's valid records. */
export interface SummaryStat {
  key: string;
  label: string;
  value: number;
  /** "percent" means `value` is a 0 to 1 share. */
  format: "percent" | "number";
  basis: number;
}

/** A share of points against an average registered opponent, with its range (0 to 1). */
export interface PointShare {
  pointShare: number;
  low: number;
  high: number;
}

/**
 * Who a one-on-one match was against, as far as the viewer may know. The API sends a name and
 * id only when the viewer could open that player's own profile.
 */
export interface Opponent {
  /** False for an opponent who is not on the platform; nothing else about them is stored. */
  registered: boolean;
  id: string | null;
  name: string | null;
  /** How strong they were going into that month. Null when not yet reliably known. */
  strength: PointShare | null;
  /** Whether the match counted toward ratings (confirmed by a trusted source or both players). */
  counted: boolean;
}

export interface PerformanceRecord extends Omit<PerformanceEntry, "metrics"> {
  metrics: Record<string, number | string | boolean>;
  /** Why the record fails its sport module. Null when valid, or when the viewer may not see it. */
  problems: string[] | null;
  /** One-on-one sports only. */
  opponent?: Opponent | null;
}

/**
 * The table tennis rating (apps/api/app/services/rating.py, graded in ml/README.md). When
 * `shown` is false there is no number, and `note` says why.
 */
export interface Rating {
  shown: boolean;
  pointShare: number | null;
  low: number | null;
  high: number | null;
  /** Chance of winning a best-of-five match against an average registered opponent. */
  matchWin: number | null;
  ratedMatches: number;
  population: string;
  note: string | null;
}

/**
 * One kind of performance record, laid out by its sport module
 * (packages/shared/sports/<sport>.json). This screen knows nothing about any sport; it renders
 * the columns and statistics it is given.
 */
export interface PerformanceSection {
  schemaRef: string;
  sport: string;
  periodType: string;
  label: string;
  /** False when no sport module defines this kind of record. */
  known: boolean;
  columns: MetricColumn[];
  summary: SummaryStat[];
  excludedFromSummary: number;
  entries: PerformanceRecord[];
}

/** A sport the platform has a module for. Drives the add-player screen. */
export interface SportModule {
  sport: string;
  label: string;
  roleLabel: string;
  roles: string[];
  usesTier: boolean;
  /** Which genders the sport registers. Football: male only. Table tennis: both, kept apart. */
  genders: ("male" | "female")[];
  /** What a coach can tag from match video. Empty for a sport with none yet. */
  events: EventType[];
  /** Rates read from the tags (GET /analysis/{sport}/{key}). */
  analyses?: { key: string; label: string; rateLabel: string; minAttempts: number }[];
}

export interface EventType {
  key: string;
  label: string;
  /** The keyboard key the tagging screen binds to this type. */
  shortcut: string;
  outcomes: { key: string; label: string }[];
  /** What a coach can add after the outcome (decision 0007). */
  details?: EventDetail[];
}

export interface EventDetail {
  key: string;
  label: string;
  values: { key: string; label: string }[];
  /** The outcomes it applies to; empty means all. */
  outcomes: string[];
  /** [rows, cols] when the values are a grid (a goal mouth), row by row. */
  grid: [number, number] | null;
}

/** GET /analysis/{sport}/{key}: a success rate from tagged events (decision 0007). */
export interface EventAnalysis {
  sport: string;
  key: string;
  label: string;
  rateLabel: string;
  minAttempts: number;
  minForARate: number;
  gender: string;
  group: string | null;
  ageFrom: number | null;
  ageTo: number | null;
  genders: string[];
  groups: string[];
  population: string;
  attempts: number;
  successes: number;
  /** Null below minForARate attempts. */
  rate: number | null;
  breakdown: {
    key: string;
    label: string;
    grid: [number, number] | null;
    recorded: number;
    among: string | null;
    values: { key: string; label: string; attempts: number; successes: number; rate: number | null }[];
  }[];
  leaders: {
    playerId: string;
    fullName: string;
    position: string | null;
    ageLabel: string;
    attempts: number;
    successes: number;
    rate: number;
  }[];
  qualifying: number;
  player: {
    playerId: string;
    fullName: string;
    attempts: number;
    successes: number;
    rate: number | null;
    percentile: number | null;
  } | null;
  generated: number;
  note: string;
}

/**
 * The written summary, from GET /players/{id}/summary. `summary` is null when there is none,
 * and `note` always says why, or which model wrote it and that its numbers were checked.
 */
/**
 * GET /players/{id}/age-curve: where a professional's age sits on his position's Premier League
 * minutes curve (ml/README.md, "Age curves, professionals"). Context, not a forecast. `curve` is
 * null when there is nothing to draw, and `note` says why; with a curve, `note` is set when his
 * age cannot be read on it.
 */
export interface PlayerAgeCurve {
  league: string;
  seasons: string;
  source: string;
  band: string;
  /** From this age the size of the curve's fall is not measured, only its direction. */
  directionOnlyFrom: number;
  group: string | null;
  /** Whole years on 1 September of his latest league season. */
  age: number | null;
  season: string | null;
  competition: string | null;
  /** Whether his competition is the curve's own league. */
  sameLeague: boolean;
  curve: { ages: number[]; level: number[]; low: number[]; high: number[]; players: number } | null;
  /** The README's one-year forecast test against "the same as this season". */
  forecast: { scored: number; maeCurve: number; maeSame: number; curveMinusSame: number[] } | null;
  note: string | null;
}

/** GET /players/{id}/academy-matches ("find the next <pro>"). `note` always says what this is. */
export interface AcademyMatches {
  pro: string;
  items: {
    playerId: string;
    fullName: string;
    position: string | null;
    ageLabel: string;
    /** How alike the styles are, 0 to 100. Not a level or a prediction. */
    percent: number;
    /** Up to three ways the two stand out alike among their peers, in words. */
    alike: string[];
    /** The statistic they differ on most, if they clearly differ on one. */
    differs: string | null;
  }[];
  note: string;
}

/** GET /players/{id}/similar. `items` may be empty; `note` always says what this is or why. */
export interface SimilarPlayers {
  items: {
    playerId: string;
    fullName: string;
    position: string | null;
    ageLabel: string;
    /** In standard deviations on a typical statistic. */
    distance: number;
    /** The statistics on which the two are most alike, in words. */
    alike: string[];
  }[];
  note: string;
}

export interface ProfileSummary {
  summary: string | null;
  note: string;
  model: string | null;
  /** Still being written: ask again shortly. */
  pending?: boolean;
}

/** One academy test-day result (GET /players/{id}, `testDay`). */
export interface TestResult {
  metric: string;
  /** "skill" (dribbling, passing) or "physical" (speed, agility, jump, endurance). */
  group: "skill" | "physical";
  label: string;
  unit: string;
  how: string;
  higherIsBetter: boolean;
  value: number;
  measuredAt: string;
  previous: number | null;
  previousAt: string | null;
  /** Against the age group; null without analytics consent or with too few peers. */
  percentile: number | null;
  population: string | null;
}

/** GET /test-day: a test as the coach's form shows it. */
export interface TestDefinition {
  metric: string;
  group: "skill" | "physical";
  label: string;
  unit: string;
  how: string;
  higherIsBetter: boolean;
  plausibleLow: number;
  plausibleHigh: number;
}

export interface PlayerProfile {
  player: Player;
  organizationName: string | null;
  ageLabel: string;
  latest: { heightCm: number | null; weightKg: number | null };
  growth: GrowthSeries;
  maturity: MaturityEstimate | null;
  percentiles: Percentile[];
  /** Why there are no percentiles when they are withheld on purpose (analytics consent). */
  percentilesNote?: string | null;
  /** The academy test day: latest result per test. */
  testDay?: TestResult[];
  /** Null for sports without a rating. */
  rating?: Rating | null;
  performance: PerformanceSection[];
  flags: FlagSummary[];
  flagReason: string | null;
  /** Records merged into this one (second registrations of the same player). */
  mergedRecords?: MergedRecord[];
  provenance: {
    measurementCount: number;
    performanceCount: number;
    consents: { purpose: string; granted: boolean }[];
  };
  /** What the current role is permitted to do, decided by the API, not by the frontend. */
  permissions: { canEdit: boolean; canLog: boolean; canSeeFlags: boolean; canRelease: boolean };
}

export interface MergedRecord {
  id: string;
  fullName: string;
  /** Null for a merge made before merges were recorded (some generated data). */
  mergedOn: string | null;
  mergedBy: string | null;
  /** Decided by the API: the caller may undo it, and it was recorded so it can be. */
  undoable: boolean;
}

export interface SearchResult {
  player: Player;
  organizationName: string | null;
  ageLabel: string;
  heightCm: number | null;
  matchScore: number;
  highlights: string[];
  trend: number[];
  /** True when the viewer may not see this player, so the card renders locked. */
  withheld: boolean;
  withheldReason?: string | null;
}

export interface ParsedQuery {
  chips: { label: string; understood: boolean }[];
}

export interface ComparisonMetric {
  label: string;
  unit: string;
  higherIsBetter: boolean;
  values: (number | null)[];
  /** Set when error bars overlap, so the interface reports rather than ranks. */
  indistinguishable?: boolean;
  note?: string;
  /** For an estimate: its 80% range and percentile among peers, one per player. */
  lows?: (number | null)[] | null;
  highs?: (number | null)[] | null;
  percentiles?: (number | null)[] | null;
}

/** Professionals side by side on their basic league seasons (app/services/pro_compare.py). */
export interface ComparisonSeasons {
  /** "same season" when every player is compared on one competition and season. */
  basis: string;
  caveat: string | null;
  players: {
    playerId: string;
    competition: string | null;
    season: string | null;
    clubs: string[];
    positionGroup: string | null;
    note: string | null;
  }[];
  metrics: ComparisonMetric[];
}

export interface Comparison {
  players: { player: Player; ageLabel: string; maturityOffsetYears: number | null }[];
  basis: "age" | "maturity";
  caveat: string | null;
  metrics: ComparisonMetric[];
  growth: { playerId: string; points: { date: string; value: number }[] }[];
  /** Null when none of the players has a basic league season. */
  seasons?: ComparisonSeasons | null;
}

export interface CoverageRow {
  organization: Organization;
  playerCount: number;
  /** Players under 18: staleness is over them alone, since an adult's height does not change. */
  youthPlayers: number;
  /** Null for an organization with no measured players under 18. */
  lastSubmissionDays: number | null;
  medianStalenessDays: number | null;
  consentCompletePct: number;
  openFlags: number;
}

export interface OversightSummary {
  sport: Sport;
  playersTracked: number;
  academiesReporting: number;
  stalePct: number;
  openFlags: number;
  /** All 27 governorates, empty ones included, most players first. */
  byRegion: { code: string; region: string; regionAr: string; players: number; clubs: number; populationM: number }[];
  /** Players at an Egyptian club with no governorate set. */
  playersWithoutGovernorate: number;
  /** `other`: players with no tier, since tiers are football's. */
  byAgeTier: { age: number; pro: number; youth: number; diaspora: number; other: number }[];
  academies: CoverageRow[];
  diaspora: { total: number; under21: number; newThisMonth: number };
}

export interface IntegrityFlag {
  id: string;
  type: "fraud" | "duplicate" | "anomaly";
  status: "open" | "confirmed" | "dismissed" | "needs_info";
  playerName: string;
  organizationName: string | null;
  raisedAt: string;
  ageDays: number;
  /** The rule that raised it, e.g. "fraud.age_misrepresentation". */
  detector: string | null;
  /** Null when the rule has no calibrated probability, which is every detector today. */
  confidence: number | null;
  reason: string;
  evidence: string[];
  /** Populated for duplicate flags only. */
  records?: {
    label: string;
    playerId: string;
    otherPlayerId: string;
    createdAt: string;
    measurementCount: number;
    source: string;
    fields: { field: string; a: string; b: string; differs: boolean }[];
  } | null;
  history: { at: string; who: string; what: string }[];
}

/** POST /players/import/preview and /players/import. See apps/api/app/services/imports.py. */
export interface PlayerImport {
  fileProblems: string[];
  rows: {
    /** Line in the file, counting the header as 1. */
    line: number;
    name: string;
    /** Preview: ready, confirm or rejected. After an import: created, skipped or rejected. */
    status: "ready" | "confirm" | "rejected" | "created" | "skipped";
    problems: string[];
    warnings: string[];
    playerId: string | null;
  }[];
  counts: Record<string, number>;
  saved: boolean;
}

/** GET /players/{id}/radar. See apps/api/app/services/radar.py. */
/** Non-penalty goals against non-penalty xG; GET /players/{id}/pro-seasons. */
export interface Finishing {
  npGoals: number;
  npxg: number;
  /** 10th to 90th percentile of goals an ordinary finisher scores from these chances. */
  low: number | null;
  high: number | null;
  verdict: "above" | "below" | "in line" | "too few chances";
  seasons: number;
}

/** GET /squad/measuring-plan: whom to measure today, and why (ml/decisions/measurement.py). */
export interface MeasuringPlan {
  capacity: number;
  /** Enough places for everyone to be measured about every three months. */
  suggested: number;
  squad: number;
  plannedFrom: number;
  /** Squad members whose analytics consent is not in effect: not planned. */
  withoutConsent: number;
  players: {
    player: Player;
    ageLabel: string;
    readingsLastYear: number;
    daysSinceLast: number | null;
    reasons: string[];
  }[];
}

/** A club's strength in its league season (ml/pro/team_strength.py), from xG per match. */
export interface ClubStrength {
  strength: number;
  rank: number;
  of: number;
  xgFor: number;
  xgAgainst: number;
}

export interface ClubContext {
  name: string | null;
  rank: number | null;
  of: number | null;
  xgFor: number | null;
  xgAgainst: number | null;
  /** Share of the club's league minutes, 0 to 1. */
  minutesShare: number;
  /** Goals plus assists as a share of the club's goals. */
  goalShare: number | null;
}

/** GET /players/{id}/estimates: rates against league peers, shrunk by how much has been seen. */
export interface TalentEstimates {
  /** Newest first. */
  seasons: {
    competition: string;
    season: string;
    group: string | null;
    minutes: number;
    /** The club the season was played for: strength rank from xG for and against, and shares. */
    club: ClubContext | null;
    measures: {
      key: string;
      label: string;
      /** "non-penalty goals", "assists": for sentences. */
      words: string;
      count: number;
      raw: number | null;
      estimate: number;
      low: number;
      high: number;
      /** How much of the estimate is the player's own record, 0 to 1. */
      weight: number;
      peerRate: number;
      k: number;
      percentile: number;
      percentileLow: number;
      percentileHigh: number;
      peers: number;
    }[];
    /** Why a season has no measures (a goalkeeper, too few peers). */
    note: string | null;
  }[];
  note: string | null;
}

export interface ProSeasons {
  /** Newest first. */
  seasons: {
    season: string;
    competition: string;
    club: string | null;
    minutes: number;
    finishing: Finishing;
    /** Null for the first season the league data covers. */
    breakout: { flagged: boolean; score: number | null; reason: string; considered: boolean } | null;
  }[];
  career: Finishing | null;
  trends: {
    season: string;
    previous: string;
    minutesBefore: number;
    minutesAfter: number;
    changes: { key: string; label: string; before: number; after: number; unit: string }[];
  }[];
  note: string | null;
}

export interface PlayerRadar {
  axes: {
    key: string;
    label: string;
    value: number;
    unit: string;
    /** 1 to 99, higher is better; null when there are too few comparable players. */
    percentile: number | null;
    comparedWith: number;
  }[];
  /** Who the percentiles are among, in words; null when there is no radar. */
  population: string | null;
  note: string;
}

/** GET /explore/scatter. See apps/api/app/services/explore.py. Echoes the filters it used. */
export interface Scatter {
  sport: string;
  gender: "male" | "female";
  /** Football position group; null for every position, and always null in table tennis. */
  group: string | null;
  ageFrom: number | null;
  ageTo: number | null;
  x: string;
  y: string;
  stats: { key: string; label: string; unit: string; higherIsBetter: boolean }[];
  genders: ("male" | "female")[];
  groups: string[];
  /** Only players the viewer may open; `total` counts the whole group. */
  points: {
    playerId: string;
    fullName: string;
    position: string | null;
    ageLabel: string;
    tier: string | null;
    club: string | null;
    x: number;
    y: number;
    /** Every statistic on record, and its percentile among the whole group (higher is better). */
    values: Record<string, number>;
    percentiles: Record<string, number>;
  }[];
  /** The whole group's spread on each statistic, in equal steps from low to high. */
  distributions: { key: string; low: number; high: number; median: number; counts: number[] }[];
  /** Rank correlation of x and y over the group, -1 to 1; null when the group is small. */
  relation: number | null;
  /** Null when the group is too small for median lines to mean anything. */
  medians: { x: number; y: number } | null;
  total: number;
  population: string;
  focus: string | null;
  note: string;
}

export interface ScatterQuery {
  sport?: string;
  gender?: string;
  group?: string;
  ageFrom?: number;
  ageTo?: number;
  x?: string;
  y?: string;
  focus?: string;
  /** With a focus and no ages: use the focus player's own age band (the API's default). */
  ownAge?: boolean;
}

/** One leader on a board. `percentile` is among the whole group, higher is better. */
export interface Leader {
  playerId: string;
  fullName: string;
  position: string | null;
  ageLabel: string;
  value: number;
  percentile: number;
  /** Only on a board's `focus`: their place among the players the viewer may open. */
  rank: number | null;
}

/** GET /explore/leaders. See apps/api/app/services/explore.py. Echoes the filters it used. */
export interface Leaders {
  sport: string;
  gender: "male" | "female";
  group: string | null;
  ageFrom: number | null;
  ageTo: number | null;
  stats: Scatter["stats"];
  genders: ("male" | "female")[];
  groups: string[];
  boards: {
    key: string;
    label: string;
    unit: string;
    higherIsBetter: boolean;
    comparedWith: number;
    /** Null when too few players have it or all are equal; `leaders` is then empty. */
    median: number | null;
    leaders: Leader[];
    focus: Leader | null;
  }[];
  total: number;
  shown: number;
  population: string;
  /** The governorate the list is narrowed to (ISO 3166-2:EG), and how many listed players are
   * at a club there. Percentiles are still among the whole group. */
  region: string | null;
  listed: number;
  focus: string | null;
  note: string;
}

/** POST /assistant. See apps/api/app/services/assistant.py. No number in it is the model's. */
export interface AssistantAnswer {
  question: string;
  reading: {
    intent:
      | "leaders" | "player" | "similar" | "compare" | "breakouts" | "overlooked"
      | "pro_leaders" | "unsupported";
    sport: string | null;
    gender: string | null;
    positionGroup: string | null;
    ageFrom: number | null;
    ageTo: number | null;
    statistic: string | null;
    players: string[];
    /** League seasons only (intent "pro_leaders"): a league key and a season like "2023/24". */
    league: string | null;
    season: string | null;
    /** League seasons only: true when the question asks only for Egypt-eligible players. */
    egyptEligible: boolean;
    /** The one governorate the question named (ISO 3166-2:EG), read by rule. */
    region: string | null;
  };
  /** The reading in words, for "How this was read". */
  chips: string[];
  answer: string;
  columns: string[];
  /** `playerId` is set when the first cell is a player the viewer may open. */
  rows: { playerId: string | null; cells: string[] }[];
  /** The screen that shows the same thing, where the filters can be set by hand. */
  link: { label: string; href: string } | null;
  note: string;
  /** The same results drawn as cards and bars (BLOCKS in apps/api/app/services/assistant.py). */
  blocks: AssistantBlock[];
  /** Questions to ask next, about the players in this answer. */
  followUps: string[];
  /** "model" when the local language model read the question; "rules" when it was not running
   * (or ASSISTANT_READER=rules) and fixed rules read it (app/services/rule_reader.py). */
  reader: "model" | "rules";
  /** The model that read it; null when the rules did. */
  model: string | null;
  /** "ar" when the question was asked in Arabic: the answer's own sentences are Arabic. */
  language: "en" | "ar";
  /** What the question asked for that the answer does not use, and why, in its language. */
  notUsed: string[];
}

export type AssistantBlock =
  | {
      type: "bars";
      title: string;
      items: { label: string; sub: string; display: string; percentile: number | null; playerId: string | null }[];
    }
  | {
      type: "people";
      title: string | null;
      items: { playerId: string; name: string; sub: string; text: string; tags: string[] }[];
    }
  | {
      type: "verdict";
      playerId: string;
      grade: string | null;
      recommendation: string | null;
      confidence: string;
      summary: string;
      context: string;
      areas: { label: string; grade: string | null }[];
    }
  | {
      type: "compare";
      players: { playerId: string; name: string }[];
      rows: { label: string; cells: { display: string; percentile: number | null }[] }[];
    };

/** One event tagged from match video. See apps/api/app/services/events.py. */
export interface MatchEvent {
  id: string;
  playerId: string;
  /** Only on a match's list, where several players' tags are shown together. */
  playerName: string | null;
  matchDate: string;
  matchLabel: string | null;
  eventType: string;
  outcome: string;
  /** 0 to 100: own goal line to the opponent's, as the team attacks. Null when not placed. */
  x: number | null;
  /** 0 to 100: left touchline to right. */
  y: number | null;
  videoSeconds: number | null;
  /** {detail: value}, as the sport module defines them. */
  details?: Record<string, string>;
  /** Numbers a data source supplied, by the module's `measures`: a StatsBomb shot's xG. */
  measures?: Record<string, number>;
}

/** GET /events: one match's tags for the coach's club. */
export interface MatchTags {
  matchDate: string;
  matchLabel: string | null;
  events: MatchEvent[];
  /** Totals the tags add up to, beside what was logged for that date (null: nothing logged). */
  players: {
    playerId: string;
    playerName: string;
    tagged: Record<string, number>;
    logged: Record<string, number | null> | null;
  }[];
}

/** GET /players/{id}/events. */
export interface PlayerEvents {
  events: MatchEvent[];
  matches: number;
  /** "<type>.<outcome>" to how many. */
  counts: Record<string, number>;
  note: string;
}

/** POST /results/import/preview and /results/import. See apps/api/app/services/results_import.py. */
export interface ResultsImport {
  fileProblems: string[];
  rows: {
    line: number;
    /** "Player A v Player B", as written in the file. */
    name: string;
    event: string;
    /** Preview: ready, duplicate or rejected. After an import, imported instead of ready. */
    status: "ready" | "imported" | "duplicate" | "rejected";
    problems: string[];
    warnings: string[];
    /** Worked out from the game scores, e.g. "3-1 (42-31 points), best of 5, for <name>". */
    score: string | null;
  }[];
  counts: Record<string, number>;
  saved: boolean;
  recordsWritten: number;
}

/** Team gap analysis (decision 0003); GET /gaps, /gaps/club/{id}, /gaps/national. */
export interface GapOptions {
  clubs: { id: string; name: string; competition: string; seasons: string[] }[];
  /** `basic`: a group for players with basic league seasons (FootyStats), ranked on talent estimates. */
  groups: { key: string; label: string; attributes: string[]; basic: boolean }[];
  /** `estimated`: ranked on its talent estimate, not the raw rate. */
  attributes: { key: string; label: string; lowReliability: boolean; percent: boolean; estimated: boolean }[];
  minMinutes: number;
  minCohort: number;
  /** The talent estimates' rules, used for basic groups. */
  basicMinMinutes: number;
  basicMinPeers: number;
}

export interface GapCandidate {
  playerId: string;
  fullName: string;
  position: string | null;
  club: string | null;
  competition: string;
  season: string;
  minutes: number;
  /** A rate per 90, or a share from 0 to 1. */
  values: Record<string, number | null>;
  /** Null for a statistic with too few players to compare with. */
  percentiles: Record<string, number | null>;
  /** The mean of the percentiles: the ranking rule. Null when unranked. */
  mean: number | null;
  population: number;
  abroad: boolean;
}

export interface GapNeed {
  group: string;
  label: string;
  attributes: string[];
  /** Answered from basic league seasons, ranked on talent estimates. */
  basic: boolean;
  candidates: GapCandidate[];
  unranked: GapCandidate[];
}

export interface ClubGaps {
  club: { id: string; name: string | null; competition: string; season: string };
  strength: ClubStrength | null;
  /** The league has basic player seasons only, so the basic analysis was used. */
  basic: boolean;
  profile: {
    key: string;
    label: string;
    value: number | null;
    rank: number | null;
    of: number;
    better: "higher" | "lower";
    weak: boolean;
    bottomUnstable: boolean;
    percent: boolean;
    noPlayerLink: string | null;
    needs: GapNeed[];
  }[];
  /** Every club of the league season, this one included. `values` is by statistic key. */
  league: { id: string; name: string; strength: ClubStrength | null; values: Record<string, number | null> }[];
  /** This club's strength in each season on record in this league, oldest first. */
  history: (ClubStrength & { season: string })[];
  coverage: {
    group: string;
    label: string;
    attributes: string[];
    population: number;
    players: {
      playerId: string;
      fullName: string;
      position: string | null;
      minutes: number;
      share: number;
      percentiles: Record<string, number | null>;
      ranked: boolean;
    }[];
  }[];
  minMinutes: number;
}

export interface NationalGaps {
  needs: GapNeed[];
  minMinutes: number;
}

/** A player as a home page lists them. */
export interface PlayerCard {
  playerId: string;
  fullName: string;
  position: string | null;
  tier: string | null;
  ageLabel: string;
  club: string | null;
  isMinor: boolean;
}

/** GET /home/scout. */
export interface ScoutHome {
  firstName: string | null;
  shortlist: (PlayerCard & { note: string; savedAt: string })[];
  /** Saved players the scout can no longer see. */
  withheld: number;
  breakouts: (PlayerCard & { season: string; reason: string; minutesBefore: number; minutesAfter: number })[];
  breakoutSeason: string | null;
  overlooked: (PlayerCard & { reason: string; status: string })[];
}

/** Which of the four steps a case is at, worked out by the API (services/cases.py). */
export type CaseStep = "watch" | "check" | "decide" | "decided";
export type CaseVerdict = "sign" | "watch" | "drop";

/** A question about the player's record. "unknown": nobody can answer it yet. */
export interface CaseCheck {
  key: string;
  label: string;
  state: "ok" | "open" | "unknown";
  detail: string;
}

/** The release check (apps/api/app/services/release.py). */
export type ReleaseAnswer = "keep" | "wait" | "release";

export interface ReleaseOpinion {
  available: boolean;
  /** Why there is no opinion; the rest is null then. */
  reason: string | null;
  headline: string | null;
  /** Whether the matches on record are enough to say anything. */
  steady: boolean | null;
  /** The place, its range and the share are null unless the headline is a warning. Which fifth of the
   * ranking, 0 the top one. */
  group: number | null;
  rank: number | null;
  rankLow: number | null;
  rankHigh: number | null;
  pool: number | null;
  strengths: string | null;
  points: string[];
  matches: number | null;
  minutes: number | null;
  share: number | null;
  shareLow: number | null;
  shareHigh: number | null;
}

export interface ReleaseCheck {
  playerId: string;
  fullName: string;
  opinion: ReleaseOpinion;
  checks: CaseCheck[];
  /** Newest first. */
  decisions: {
    decision: ReleaseAnswer;
    reason: string;
    decidedOn: string;
    decidedBy: string | null;
    rank: number | null;
    pool: number | null;
  }[];
}

export interface CaseEntry {
  id: string;
  kind: "report" | "decision";
  author: string | null;
  mine: boolean;
  writtenOn: string;
  body: string;
  watchedOn: string | null;
  matchLabel: string | null;
  rating: number | null;
  verdict: CaseVerdict | null;
}

/** An organisation's file on one player. */
export interface ScoutCase {
  step: CaseStep;
  reportsWanted: number;
  openedBy: string | null;
  openedOn: string;
  foundVia: "overlooked" | "breakout" | "scout";
  foundReason: string;
  checks: CaseCheck[];
  entries: CaseEntry[];
}

/** GET /players/{id}/case */
export interface PlayerCase {
  organization: string | null;
  canOpen: boolean;
  case: ScoutCase | null;
}

export type CaseListItem = PlayerCard & ScoutCase;

/** GET /cases */
export interface CaseList {
  organization: string | null;
  cases: CaseListItem[];
  withheld: number;
}

/** One statistic on a scouting report. */
export interface ReportEvidence {
  key: string;
  label: string;
  value: number;
  unit: string;
  percentile: number;
  /** The median of the players the percentile is among. */
  median: number;
  /** Repeats poorly between half seasons, so it deserves less weight. */
  lowReliability: boolean;
}

/** GET /players/{id}/scouting-report, `report`. */
export interface ScoutingReport {
  playerId: string;
  season: string;
  competition: string;
  club: string | null;
  group: string;
  groupLabel: string;
  minutes: number;
  population: number;
  level: number | null;
  levelGrade: string | null;
  recommendation: string | null;
  confidence: string;
  areas: {
    key: string;
    label: string;
    score: number | null;
    grade: string | null;
    /** Whether the player's role is graded on this area. */
    graded: boolean;
    evidence: ReportEvidence[];
  }[];
  strengths: ReportEvidence[];
  weaknesses: ReportEvidence[];
  summary: string;
  wouldChange: string[];
  notInData: string[];
  young: boolean;
  finishing: Finishing;
  breakout: { flagged: boolean; score?: number | null; reason: string; considered: boolean } | null;
  /** Three lines read from the numbers: what stands out, the weakest area, a caution. */
  case: { kind: "strength" | "weakness" | "caution"; headline: string; detail: string }[];
  /** Every season on record; `selected` is the one graded here. */
  seasons: {
    competition: string;
    season: string;
    club: string | null;
    minutes: number;
    gradable: boolean;
    selected: boolean;
    goals: number;
    assists: number;
    npxg: number;
    xa: number;
  }[];
  /** Seasons that look most alike, style not level (ml/pro/style.py). */
  similar: {
    playerId: string;
    fullName: string;
    competition: string;
    season: string;
    club: string | null;
    minutes: number;
    /** Percent. */
    similarity: number;
  }[];
  /** Where the data has locations (StatsBomb): the season's shots, key passes and touch map. */
  pitch: {
    shots: { x: number; y: number; outcome: string; xg: number | null; situation: string | null }[];
    keyPasses: { x: number; y: number; endX: number; endY: number; outcome: string; xa: number | null }[];
    /** 96 counts, 8 rows of 12, or null when the season has no locations. */
    touchMap: number[] | null;
    matches: number;
    eventSource: string | null;
    /** Whose xG the shots carry: "northstar" (our own model) or "statsbomb". */
    xgModel: string | null;
  } | null;
}

/** GET /oversight/strongest: the strongest rated players of one gender. */
export interface StrongestGroup {
  gender: string;
  population: string;
  players: {
    playerId: string;
    fullName: string;
    organization: string | null;
    pointShare: number;
    low: number;
    high: number;
    ratedMatches: number;
  }[];
}

/** A diaspora submission's season: a football.season_basic.v1 record (decision 0011). */
export interface SubmittedSeason {
  competition: string;
  season: string;
  metrics: Record<string, number | string>;
}

export interface SubmissionMatch {
  kind: "player" | "submission";
  id: string;
  fullName: string | null;
  dateOfBirth: string | null;
  /** The identity engine's probability; null for the submitter's own record. */
  probability: number | null;
  evidence: string[];
  dobLevel: string | null;
}

export interface SubmissionCheck {
  key: string;
  label: string;
  /** clear, attention, not_run or info. Only validation refuses, at the form. */
  outcome: "clear" | "attention" | "not_run" | "info";
  summary: string;
  matches: SubmissionMatch[];
}

export type SubmissionStatus = "pending" | "awaiting_consent" | "needs_info" | "approved" | "rejected";

/** GET /submissions/{id}. Seen by its submitter and federation staff only. */
export interface Submission {
  id: string;
  status: SubmissionStatus;
  submitterRole: string;
  submittedByName: string | null;
  mine: boolean;
  fullName: string;
  knownAs: string | null;
  dateOfBirth: string;
  isMinor: boolean;
  sex: string | null;
  nationality: string[];
  eligibilityBasis: string;
  position: string | null;
  clubName: string;
  clubCountry: string;
  competition: string | null;
  sourceUrl: string;
  note: string;
  seasons: SubmittedSeason[];
  consent: { signed?: boolean; guardianName?: string | null; on?: string };
  checks: SubmissionCheck[];
  createdAt: string;
  updatedAt: string;
  reviewedAt: string | null;
  reviewReason: string | null;
  playerId: string | null;
}

export interface SubmissionInput {
  fullName: string;
  knownAs?: string | null;
  dateOfBirth: string;
  sex?: string | null;
  nationality: string[];
  eligibilityBasis: string;
  position?: string | null;
  clubName: string;
  clubCountry: string;
  competition?: string | null;
  sourceUrl: string;
  note: string;
  seasons: SubmittedSeason[];
  consent?: { signed: boolean; guardianName?: string | null } | null;
}

/** GET /players/{id}/submitted-seasons: from approved submissions, never counted in analytics. */
export interface SubmittedSeasons {
  submissions: {
    submissionId: string;
    clubName: string;
    clubCountry: string;
    competition: string | null;
    sourceUrl: string;
    submitterRole: string;
    approvedAt: string | null;
    seasons: SubmittedSeason[];
  }[];
  note: string | null;
}

/* -------------------------------------------------------------- match insights */

export interface InsightOptions {
  competitions: { name: string; seasons: string[]; clubs: { id: string; name: string }[] }[];
}

export interface InsightCard {
  key: string;
  verdict: "better" | "worse";
  sureness: "clear" | "worth watching";
  z: number;
  headline: string;
  body: string;
  /** Whether cards like it carried on in the evaluation (ml/README.md, "Match insights"). */
  record: string;
  pastOnly: boolean;
  actual: number;
  expected: number;
  sample: number;
  sampleUnit: string;
  window: string;
  rank: number | null;
  of: number | null;
}

export interface InsightMatch {
  matchId: string;
  date: string;
  opponent: string;
  atHome: boolean;
  goalsFor: number;
  goalsAgainst: number;
  xgFor: number;
  xgAgainst: number;
  /** What the team rating expected before kickoff, from earlier matches only. */
  expectedFor: number;
  expectedAgainst: number;
}

export interface ClubInsights {
  club: { id: string; name: string };
  competition: string;
  season: string;
  seasons: string[];
  matchesPlayed: number;
  window: number;
  cards: InsightCard[];
  recent: InsightMatch[];
}

/* ------------------------------------------------------------------ match video (app/routers/video.py) */

/** A number the sport module names (packages/shared/sports, videoPeriods). */
export interface VideoField {
  key: string;
  title: string;
  unit: string | null;
}

export interface VideoListItem {
  id: string;
  title: string;
  source: string;
  startSeconds: number;
  durationSeconds: number;
  players: number;
  /** Whether this clip's numbers were measured against hand-drawn boxes. */
  graded: boolean;
  teams: { team: number; metrics: Record<string, number> }[];
}

/** Who a coach said a track is. The id and name are null when the caller may not open that file. */
export interface TrackName {
  playerId: string | null;
  fullName: string | null;
  removable: boolean;
}

/** One track: a player as the camera followed them, and their name once a coach gave it. */
export interface VideoPlayer {
  track: number;
  team: number;
  role: "player" | "keeper";
  metrics: Record<string, number>;
  /** Pitch metres: x 0 to 105 along, y 0 to 68 across. */
  meanXy: [number, number];
  /** Samples per 5 m cell, rows across the pitch, columns along it. */
  heatmap: number[][];
  name: TrackName | null;
}

export interface VideoShapePoint {
  t: number;
  width: number;
  depth: number;
  compactness: number;
  lineHeight: number;
  centreX: number;
  centreY: number;
}

export interface VideoTeam {
  team: number;
  /** x of the goal line this team defends (0 or 105). */
  ownGoalX: number;
  metrics: Record<string, number>;
  timeline: VideoShapePoint[];
  heatmap: number[][];
}

export interface VideoAccuracy {
  gradedAgainst: string;
  recall: number;
  precision: number;
  mota: number;
  idf1: number;
  distanceErrorMedian: number;
  topSpeedErrorMedianMs: number;
  lineHeightErrorMedianM: number;
}

export interface VideoDetail {
  id: string;
  title: string;
  source: string;
  startSeconds: number;
  durationSeconds: number;
  stepSeconds: number;
  pitchLength: number;
  pitchWidth: number;
  cell: number;
  playerFields: VideoField[];
  teamFields: VideoField[];
  players: VideoPlayer[];
  teams: VideoTeam[];
  accuracy: VideoAccuracy | null;
  /** Uploaded clips: how far the camera map misses the coach's own pitch marks, in metres. */
  mapError: number | null;
  /** The ball, when the clip was run through the ball detector (ml/vision/ball.py). */
  ball: VideoBall | null;
  sport: string;
  /** The day of the match, once known. */
  playedOn: string | null;
  /** Whether the caller may say who a tracked player is. */
  canName: boolean;
  /** Whether the clip kept where its players were over time. */
  hasReplay: boolean;
  /** Whether the video itself can be played, and drawn on. */
  hasVideo: boolean;
}

/** Where the grass is in the picture: the pixel of a grid of pitch points, x running fastest. */
export interface VideoView {
  frame: [number, number];
  /** First metre, metres between points, how many. */
  x: [number, number, number];
  y: [number, number, number];
  pixels: ([number, number] | null)[];
}

/** One track over part of a clip: `start` is the first sample's number from the clip's start. */
export interface ReplayTrack {
  track: number;
  team: number;
  role: "player" | "keeper";
  start: number;
  /** Pitch metres; null where the player was not seen. */
  xy: ([number, number] | null)[];
}

/** A moment somebody kept from a clip, as the server read it. */
export interface VideoMark {
  id: string;
  mine: boolean;
  first: number;
  second: number | null;
  kick: number;
  arrive: number | null;
  kind: VideoMoment["kind"];
  verdict: VideoMoment["verdict"];
  xg: number | null;
  wasRight: boolean | null;
}

/** What one player's saved moments add up to. */
export interface VideoMarkTotal {
  track: number;
  passes: number;
  opened: number;
  runs: number;
  lost: number;
  shots: number;
  forwardM: number;
  dangerAdded: number;
  xg: number;
  xa: number;
}

export interface VideoMarks {
  marks: VideoMark[];
  totals: VideoMarkTotal[];
}

/** Which team would reach each patch of the pitch first, at every sample. */
export interface VideoSpace {
  cols: number;
  rows: number;
  step: number;
  first: number;
  /** One of 36 levels a patch (0 to 9, a to z), row by row: 0 surely team 1's, z surely team 0's. */
  frames: (string | null)[];
  passes: number;
  ownerGotIt: number;
  closestGotIt: number;
}

/** Colours read from the video, #rrggbb. Null where the picture was not clear enough. */
export interface VideoClothes {
  shirt: string | null;
  shorts: string | null;
  socks: string | null;
}

export type VideoKit = VideoClothes & { team: number; keeper: VideoClothes };

export interface VideoReplay {
  kits: VideoKit[];
  /** Seconds between samples. */
  step: number;
  view: VideoView | null;
  tracks: ReplayTrack[];
  /** How often the verdicts matched the hand-drawn players, and how often a shot followed them. */
  grade: {
    actions: number;
    clicks: number;
    verdictGiven: number;
    verdictRight: number;
    calmClicks: number;
    calmCalledDangerous: number;
    shotAfterOpened: number;
    shotAfterCalm: number;
  };
}

/** What the players around one marked pass were doing. Null where the tracks cannot say. */
/** A teammate the player on the ball could have passed to. */
export interface PassOption {
  track: number;
  /** That the pass arrives, 0 to 1. */
  chance: number;
  /** Of a shot within ten seconds, had they got it there. */
  danger: number;
  space: number;
  metres: number;
  offside: boolean;
  on: boolean;
  better: boolean;
}

/** One marked action. What the tracks cannot say is null. */
export interface VideoMoment {
  kind: "pass" | "carry" | "lost" | "shot";
  first: number;
  second: number | null;
  kick: number;
  arrive: number | null;
  verdict: "opened" | "threat" | "forward" | "calm" | "exposed" | null;
  agree: number | null;
  before: number | null;
  after: number | null;
  pressure: { track: number; metres: number; free: boolean } | null;
  pace: {
    track: number;
    kmh: number;
    defender: number;
    defenderKmh: number;
    metresApart: number;
    faster: boolean;
  } | null;
  options: PassOption[];
  shot: { xg: number; metres: number; angle: number; inTheWay: number } | null;
  metres: number | null;
  forward: number | null;
  behindBall: number | null;
  won: number | null;
  attacksRight: boolean | null;
  /** The offside line when the ball was played, metres along the pitch. */
  offsideLine: number | null;
}

export interface TeamFreeze {
  team: number;
  players: number;
  outline: [number, number][];
  width: number;
  depth: number;
  area: number;
  back: number[];
  gap: { metres: number; between: [number, number] } | null;
}

/** A paused moment: shapes, and who the player on the ball could find. */
export interface VideoFreeze {
  t: number;
  teams: TeamFreeze[];
  holder: number | null;
  danger: number | null;
  options: PassOption[];
  attacksRight: boolean | null;
  /** The offside line when the ball was played, metres along the pitch. */
  offsideLine: number | null;
}

/** What the tracks say with nobody marking anything. */
export interface VideoMovement {
  players: { track: number; team: number; roomM: number | null; finalThird: number | null }[];
  sprints: { track: number; team: number; start: number; t: number; kmh: number }[];
  sprintsChecked: number;
  sprintsReal: number;
  roomOffM: number;
}

/** A point of the pitch a coach marks on their video. x and y are shares of its length and width. */
export interface PitchPoint {
  key: string;
  label: string;
  required: boolean;
  x: number;
  y: number;
}

/** A match video a coach sent in (app/services/video_upload.py). */
export interface VideoUpload {
  id: string;
  title: string;
  playedOn: string;
  sizeBytes: number;
  /** `kept`: arrived, and only for cutting clips from. */
  status: "receiving" | "waiting" | "processing" | "done" | "failed" | "kept";
  /** When failed: why, in words for the coach. */
  problem: string | null;
  videoId: string | null;
  createdAt: string;
}

export interface VideoUploads {
  /** False when this server has nowhere to keep videos. */
  enabled: boolean;
  maxBytes: number;
  points: PitchPoint[];
  uploads: VideoUpload[];
}

/** A club the coach's own club can meet (GET /opponents). */
export interface LeagueOpponent {
  id: string;
  name: string;
  next: boolean;
}

export type ClipPhase = "attack" | "defence" | "set_piece" | "other";

/** A few seconds a coach kept about an opponent: from an uploaded video, or a saved moment. */
export interface OpponentClip {
  id: string;
  phase: ClipPhase;
  note: string;
  author: string | null;
  createdAt: string;
  title: string;
  playedOn: string | null;
  start: number;
  end: number;
  /** One of the two: which video to play. */
  uploadId: string | null;
  videoId: string | null;
  /** Of a saved moment: where the footage came from, and what the reading said. */
  source: string | null;
  kind: VideoMark["kind"] | null;
  verdict: VideoMark["verdict"];
}

export type OpponentClipInput = { phase: ClipPhase; note: string } & (
  | { markId: string }
  | { uploadId: string; start: number; end: number }
);

export interface VideoUploadInput {
  title: string;
  playedOn: string;
  sizeBytes: number;
  pitchLength: number;
  pitchWidth: number;
  frameWidth: number;
  frameHeight: number;
  points: Record<string, [number, number]>;
}

/** One player's part of one clip, in their file (GET /players/{id}/video). */
export interface PlayerClip {
  videoId: string;
  /** False when the clip is another academy's: this player's part is all the reader may see. */
  canOpen: boolean;
  title: string;
  source: string;
  playedOn: string;
  durationSeconds: number;
  pitchLength: number;
  pitchWidth: number;
  cell: number;
  fields: VideoField[];
  player: VideoPlayer;
  accuracy: VideoAccuracy | null;
}

export interface VideoPass {
  /** Seconds from the clip's start, when the passer last had the ball. */
  t: number;
  team: number;
  /** False: the other team got it next (a turnover). */
  complete: boolean;
  fromXy: [number, number];
  toXy: [number, number];
}

/** Graded against the events annotated for the match (ml/vision/evaluate_ball.py). */
export interface VideoBallAccuracy {
  gradedAgainst: string;
  events: number;
  ballSeenAtEvents: number;
  ballErrorMedianM: number | null;
  possessionTeamRight: number | null;
  truePasses: number;
  ourPasses: number;
  matched: number;
  precision: number;
  recall: number;
}

export interface VideoBall {
  /** The ball detector's model file. */
  model: string;
  /** Only the passes we are fairly sure of (ball.py --sure); most real passes are left out. */
  surePassesOnly: boolean;
  searchedFrames: number;
  seenFrames: number;
  /** [seconds, x metres, y metres] wherever the ball was seen. */
  path: [number, number, number][];
  /** Share of the time the ball was at a team's feet. */
  possession: { team: number; share: number }[];
  passes: VideoPass[];
  accuracy: VideoBallAccuracy | null;
}

/** GET /clubs. */
export interface ClubChoices {
  competition: string | null;
  season: string | null;
  clubs: { id: string; name: string; position: number; points: number }[];
}

export interface ClubPerson {
  playerId: string;
  fullName: string;
  /** Null when no birthday is on record. */
  age: number | null;
  /** League goals, known for the league's listed top scorers only: null is "not known". */
  goals: number | null;
  clubId: string;
  club: string;
  canOpen: boolean;
}

export type SquadGroup = "goalkeeper" | "defender" | "midfielder" | "forward";

export interface ClubMetric {
  key: "scored" | "conceded" | "home" | "away";
  label: string;
  value: number | null;
  rank: number | null;
  of: number;
  better: "higher" | "lower";
  weak: boolean;
  strong: boolean;
  average: number | null;
  /** The position group that answers it, or null. */
  group: SquadGroup | null;
  values: Record<string, number | null>;
  lastSeason: { season: string; rank: number; of: number; weak: boolean } | null;
}

/** GET /clubs/{id} (apps/api/app/services/club_home.py). */
export interface ClubHome {
  club: { id: string; name: string };
  competition: string;
  season: string;
  asOf: string;
  position: number;
  of: number;
  record: {
    matches: number; wins: number; draws: number; losses: number; points: number;
    goalsFor: number; goalsAgainst: number; cleanSheets: number | null;
  };
  metrics: ClubMetric[];
  form: { date: string; home: boolean; opponent: string; scored: number; conceded: number }[];
  /** Where to look: the league's scorers, and the clubs best at what this one lacks. */
  looks: {
    metric: ClubMetric["key"];
    group: SquadGroup;
    scorers: ClubPerson[];
    clubs: { id: string; name: string; position: number; value: number; players: ClubPerson[] }[];
  }[];
  squad: { group: SquadGroup; players: ClubPerson[] }[];
  clubs: { id: string; name: string; position: number }[];
}

export interface ClubResult {
  date: string;
  home: boolean;
  opponent: string;
  scored: number;
  conceded: number;
}

export interface NextSide {
  id: string;
  name: string;
  position: number;
  points: number;
  daysRest: number | null;
  form: ClubResult[];
  /** Its record on its side of this match: at home, or away. */
  there: { home: boolean; matches: number; wins: number; draws: number; losses: number; scored: number; conceded: number };
}

export interface NextFact {
  key: "home" | "away" | "scored" | "conceded" | "winning" | "losing" | "unbeaten" | "winless" | "no_goal" | "clean_sheet" | "one_scorer";
  /** Good news for whoever plays them. */
  good: boolean;
  n: number | null;
  of: number | null;
  rank: number | null;
  value: number | null;
  player: ClubPerson | null;
}

export interface NextMatch {
  day: string;
  home: boolean;
  /** Matches of these two clubs played since the results were last loaded. */
  uncounted: number;
  chances: { win: number; draw: number; loss: number } | null;
  graded: { matches: number; right: number; alwaysHome: number };
  club: NextSide;
  opponent: NextSide;
  compare: { key: "scored" | "conceded"; club: number | null; opponent: number | null; clubRank: number | null; opponentRank: number | null; average: number | null; better: "higher" | "lower" }[];
  facts: NextFact[];
  met: ClubResult[];
  shared: {
    count: number;
    clubPoints: number;
    clubMatches: number;
    opponentPoints: number;
    opponentMatches: number;
    rows: { id: string; name: string; position: number; club: ClubResult[]; opponent: ClubResult[] }[];
  };
  /** The published squad list. A coach reads it without opening the players' files. */
  squad: { group: SquadGroup; players: ClubPerson[] }[];
}

/** GET /clubs/{id}/next (apps/api/app/services/next_match.py). */
export interface NextOpponentPage {
  club: { id: string; name: string; position: number };
  competition: string;
  season: string;
  asOf: string;
  of: number;
  next: NextMatch | null;
}
