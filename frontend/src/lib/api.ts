export type Account = {
  account_id: number
  label: string | null
  history_exposed: boolean | null
  avatar: string | null // Steam profile picture; "" when there is none, null until the poller asked
  heroes: number[] // the heroes it played in its stored matches, most played first
}

export type MatchRow = {
  match_id: number
  start_time: number
  duration: number
  game_mode: number
  lobby_type: number
  replay_state: string
  win: number
  hero_id: number
  kills: number
  deaths: number
  assists: number
  last_hits: number
  denies: number
  gold_per_min: number
  xp_per_min: number
  net_worth: number
  items: number[]
  radiant: boolean
  /** lane to obs_lifetime come from the replay: null without one. `lane_nw_diff` is also null outside the three
   *  lanes, `obs_lifetime` (mean seconds an observer stood) when none of the player's was removed before the end. */
  lane: 'top' | 'mid' | 'bot' | 'jungle' | null
  lane_nw_diff: number | null
  obs_destroyed: number | null
  sen_destroyed: number | null
  obs_lifetime: number | null
  /** the laning numbers at 10:00 (kills and deaths before it), see dotanalyst/metrics.py; null without a replay, in
   *  a match that ended before 10:00, and (lane_cs_diff, lane_dn_diff and the two lane damages) outside the three lanes */
  lane_cs_diff: number | null
  lane_dn_diff: number | null
  last_hits_at_10: number | null
  denies_at_10: number | null
  net_worth_at_10: number | null
  xp_at_10: number | null
  damage_at_10: number | null
  damage_taken_at_10: number | null
  lane_damage_at_10: number | null
  enemy_lane_damage_at_10: number | null
  kills_by_10: number | null
  deaths_by_10: number | null
  /** camps pulled by 10:00, from the replay, null without one */
  camps_pulled_by_10: number | null
  /** whole-match replay stats, null without a replay: see dotanalyst/metrics.py; the two participations are 0-1 shares */
  camps_stacked: number | null
  kill_participation: number | null
  fight_participation: number | null
  deaths_outside_fights: number | null
  /** the other heroes in the player's lane, empty without a replay or outside the three lanes */
  lane_allies: number[]
  lane_enemies: number[]
  party_size: number // 1 queued alone; see Solo or party in IMPLEMENTATION.md (a guess counts only regular teammates)
  with_tracked: boolean
  position: 1 | 2 | 3 | 4 | 5 | null // from the replay's lanes and farm, null without a parsed replay; see IMPLEMENTATION.md
}

/** A lane within this much net worth at 10:00 counts as even */
export const EVEN = 500

export type TeammateRow = { account_id: number; label: string | null; avatar: string | null; games: number; wins: number }

export type MatchupRow = {
  hero_id: number
  with_games: number
  with_wins: number
  against_games: number
  against_wins: number
}

export type MatchPlayer = {
  player_slot: number
  account_id: number | null
  label: string | null
  name: string | null // Steam name, asked when the match was first opened
  tracked: boolean // has a profile here
  hero_id: number
  kills: number
  deaths: number
  assists: number
  last_hits: number
  denies: number
  gold_per_min: number
  xp_per_min: number
  net_worth: number
  level: number
  hero_damage: number | null
  items: number[]
}

/** One match. The lists after `players` come from the replay and are empty when there is none. */
export type MatchDetail = {
  match_id: number
  start_time: number
  duration: number
  radiant_win: boolean
  game_mode: number
  lobby_type: number
  replay_state: string
  players: MatchPlayer[]
  /** Picks and bans in draft order, from Steam's answer; empty in modes without a draft. Outside Captains Mode the bans
   *  come first, the replay's when it has them (all_bans; they belong to no side, radiant null) */
  draft: { hero_id: number; pick: boolean; radiant: boolean | null }[]
  all_bans: boolean
  player_minute: { player_slot: number; minute: number; gold: number; xp: number; net_worth: number; last_hits: number; denies: number; hero_damage: number; healing: number; camps_stacked: number; camps_pulled: number; lotuses: number }[]
  /** each player's end-of-game numbers that no other table holds whole; none for a match derived before December 2026 */
  player_totals: { player_slot: number; stuns: number; tower_damage: number; runes: number; healing: number; damage_taken: number }[]
  purchases: { player_slot: number; time: number; item: string; built_at: number | null }[]
  /** Skill points in the order they were spent; a talent's `ability` starts with special_bonus_. */
  ability_upgrades: { player_slot: number; time: number; ability: string; level: number; hero_level: number | null }[]
  /** each hero's eight talents, taken or not; none for a match derived before December 2026 */
  talents: { player_slot: number; ability: string; level: number; left: boolean }[]
  deaths: { player_slot: number; time: number; x: number | null; y: number | null; killer_slot: number | null; in_teamfight: boolean }[]
  teamfights: { n: number; start: number; end: number; deaths: number }[]
  teamfight_players: { n: number; player_slot: number; took_part: boolean; damage: number; healing: number; deaths: number; net_worth_gain: number; xp_gain: number }[]
  wards: { player_slot: number; type: 'obs' | 'sen'; x: number; y: number; placed: number; removed: number | null; killed: boolean; killed_by: number | null }[]
  /** The towers, barracks and Ancients that fell, in that order; one that is not listed stood to the end. */
  buildings: { name: string; time: number }[]
  lanes: { player_slot: number; lane: string | null }[]
}

export type TournamentRow = {
  league_id: number
  name: string
  games: number
  teams: number
  first_game: number | null // null while none of its games is stored
  last_game: number | null
}

export type TeamRow = { team_id: number; name: string | null; games: number; wins: number; last_played: number }
/** Something the poller did to one match's replay, or to none (`match_id` null). Times are unix seconds. */
export type QueueEvent = { at: number; match_id: number | null; message: string }
/** Replays parsed of those the poller can get: parsed + `waiting` (still wanted). Those it gave up on count in neither. */
export type Backlog = { parsed: number; waiting: number }
/** A poll step with work right now: what it does, since when, and how far it is when it can count its work. */
export type Running = { doing: string; since: number; done: number | null; total: number | null }
/** The progress bar's view of the poller. `running`: per step key, the steps with work right now (each checks for
 *  work every `loop_seconds` on its own); `working`: the matches being downloaded, parsed or computed right now. */
export type Progress = {
  busy: boolean
  running: Record<string, Running>
  now: number
  loop_seconds: number
  max_age_days: number
  working: number[]
  overall: Backlog
  /** replays the poller parsed since the server started; with `overall.waiting` the header bar's whole */
  session_parsed: number
  profiles: (Backlog & { account_id: number; name: string | null })[]
  tournaments: (Backlog & { league_id: number; name: string })[]
}
/** What the poller has to do: every match whose replay it still wants, in the order it takes them. */
export type QueueStatus = {
  busy: boolean
  running: Record<string, Running> // per step key, the steps with work right now
  now: number
  parser: boolean
  retry_seconds: number
  loop_seconds: number
  max_age_days: number
  states: Record<string, number>
  /** the poll steps in their order: `planned` and `finished` (since the server started) in numbers; `checked` is when
   *  the step's last round ended, null until it had one */
  steps: { key: string; name: string; planned: string; finished: string; checked: number | null }[]
  storage: { name: string; bytes: number }[] // always in the same order, so a part keeps its colour
  downloading: Download[] // replay downloads under way
  downloaded: (Download & { seconds: number; whole: boolean })[] // the last ones that ended, newest first
  queue: {
    match_id: number
    start_time: number
    accounts: QueuePlayer[] // tracked accounts that played it
    usual: QueuePlayer[] // checked league players it is a usual game of
    league: string | null // the tournament it was played in
    state: string
    tried_at: number | null
    next_try: number
    last: QueueEvent | null
  }[]
  events: QueueEvent[]
}
export type QueuePlayer = { account_id: number; name: string | null; avatar: string | null }
/** A replay download: compressed bytes as Valve sends them; `total` is null when Valve does not say the size. */
export type Download = { match_id: number; started: number; bytes: number; total: number | null }
/** A ward as a heatmap needs it: its kind, its place in map cells, and the side its owner played. */
/** time: game second placed; league: on team pages, whether the game is one of the team's tournament games;
 *  killed: on profiles, whether the enemy destroyed it */
export type WardSpot = { match_id: number; type: 'obs' | 'sen'; x: number; y: number; radiant: boolean; time: number; win: boolean; league?: boolean; removed?: number | null; killed?: boolean }
/** One hero in a team's league drafts. `open` counts the games in which neither side banned it and the other side
 *  did not pick it (`picked_against`). */
export type TeamHero = { hero_id: number; banned_against: number; banned: number; picked_against: number; open: number; picked: number; wins: number }
/** A league player's games on one hero; the numbers after `wins` are averages per game. */
export type TeamPlayerHero = { hero_id: number; games: number; wins: number; kills: number; deaths: number; assists: number; last_hits: number; gold_per_min: number; xp_per_min: number }
export type TeamDetail = {
  team_id: number
  name: string | null
  /** URL of the team's logo, null when Steam has none */
  logo: string | null
  /** Newest first. `picks` are in player slot order; `replay` says whether the game's replay is parsed. */
  games: { match_id: number; start_time: number; league: string; radiant: boolean; win: boolean; opponent_id: number; opponent: string | null; picks: number[]; picks_against: number[]; bans: number[]; bans_against: number[]; replay: boolean
    /** null while the league game is not a stored match yet */
    replay_state: string | null
    /** From the parsed replay, null without one: the game's first Tormentor and whether they drew first blood */
    tormentor: { time: number; taken: boolean; enemies_dead: number; lead: number } | null
    first_blood: boolean | null
  }[]
  heroes: TeamHero[]
  /** `wards` are those of the `replays` games of the player whose replay is parsed. `outside` are the player's last
   *  games outside the league, newest first, whatever the filters; `outside_listed` is false until they were asked for.
   *  `usual_waiting`: usual games of the last 90 days whose replay the poller still means to get, null until Refresh
   *  on the team page asked for them. `main`: one of the five most seen in their newest `RECENT_GAMES` games
   *  (`recent` of them), the others stand in. `tracked`: an account of this site, whose profile it has.
   *  `position`: the position 1-5 they took most often in these games, null when none of them has a known one. */
  players: {
    account_id: number; name: string | null; avatar: string | null; tracked: boolean; main: boolean; recent: number; last_played: number; position: number | null
    games: number; replays: number; usual_replays: number; heroes: TeamPlayerHero[]; wards: WardSpot[]; parsed: { radiant: boolean; league: boolean; win: boolean }[]
    outside_listed: boolean
    usual_waiting: number | null
    outside: { match_id: number; hero_id: number; win: boolean; role: 'safe' | 'mid' | 'off' | 'jungle' | 'none'; kills: number | null; deaths: number | null; assists: number | null }[]
  }[]
  /** Each parsed game's first Tormentor, taken by them or by the enemy: how many, and the mean time, enemies dead and
   *  net worth lead of the side that took it (null with none to average) */
  tormentors: { games: number; them: TeamTormentors; enemy: TeamTormentors }
  /** Their safe, mid and off lane at 10:00 of the parsed games: games, games ahead in net worth, mean leads */
  lanes: Record<'safe' | 'mid' | 'off', { games: number; ahead: number; net_worth: number | null; xp: number | null }>
  /** `own` is the wisdom rune in their half of the map. Contested: at least one of their heroes came to it. Kills and
   *  deaths: heroes of the enemy and of theirs that died at the rune, per game (null without games). */
  wisdom: { own: TeamWisdom; enemy: TeamWisdom }
  /** draft[k][p]: how often their (k+1)-th pick played position p+1, in their parsed Captains Mode games */
  draft: number[][]
}
export const RECENT_GAMES = 10 // queries.RECENT
export const [TEAMMATE_MATCHES, TEAMMATE_GAMES] = [500, 10] // queries.TEAMMATE_MATCHES, queries.TEAMMATE_GAMES
export type TeamTormentors = { count: number; time: number | null; enemies_dead: number | null; lead: number | null }
export type TeamWisdom = { spawns: number; contested: number; heroes: number | null; taken: number; lead: number | null; kills: number | null; deaths: number | null }

export type MetricAverage = { name: string; average: number; matches: number }

const signed = (digits: number) => (v: number) => `${v > 0 ? '+' : ''}${v.toFixed(digits)}`
const share = (v: number) => `${Math.round(100 * v)}%`
const count = (v: number) => v.toFixed(2)
/** The metrics of dotanalyst/metrics.py, in display order, each with how to print a value or an average. */
export const METRICS: { name: string; label: string; show: (v: number) => string }[] = [
  { name: 'lane_cs_diff', label: 'Lane last hits at 10:00 vs enemy lane', show: signed(1) },
  { name: 'lane_nw_diff', label: 'Lane net worth at 10:00 vs enemy lane', show: signed(0) },
  { name: 'lane_dn_diff', label: 'Lane denies at 10:00 vs enemy lane', show: signed(1) },
  { name: 'kill_participation', label: 'Kill participation', show: share },
  { name: 'fight_participation', label: 'Teamfights taken part in', show: share },
  { name: 'deaths_outside_fights', label: 'Deaths outside teamfights', show: count },
  { name: 'camps_stacked', label: 'Camps stacked', show: count },
  { name: 'obs_placed', label: 'Observers placed', show: count },
  { name: 'sen_placed', label: 'Sentries placed', show: count },
  { name: 'obs_bought', label: 'Observers bought', show: count },
  { name: 'sen_bought', label: 'Sentries bought', show: count },
  { name: 'wards_destroyed', label: 'Enemy wards destroyed', show: count },
  { name: 'obs_lifetime', label: 'Observer lifetime', show: (v) => `${Math.round(v)} s` },
]

/** The shared filters, but for another account. */
export function queryFor(query: string, accountId: number, more: Record<string, string> = {}): string {
  // set, not an object: Object.fromEntries would keep one of a repeated key, so Supports (position=4&position=5) became pos 5
  const params = new URLSearchParams(query)
  for (const [k, v] of Object.entries({ ...more, account_id: String(accountId) })) params.set(k, v)
  return params.toString()
}

export type Constants = {
  heroes: Record<number, { name: string; localized_name: string }>
  items: Record<number, string>
  /** Ability name as in replays -> the name the game shows. */
  abilities: Record<string, string>
  /** The tracked leagues, one per season: league id -> "Season 8". */
  leagues: Record<number, string>
}

export async function get<T>(path: string, query = ''): Promise<T> {
  const response = await fetch(`/api/${path}${query ? `?${query}` : ''}`)
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`)
  return response.json()
}

/** A request that makes the server do something. The server's own words are the error message. */
export async function post<T>(path: string, body?: object): Promise<T> {
  const sent = body && { body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } }
  const response = await fetch(`/api/${path}`, { method: 'POST', ...sent })
  if (!response.ok) throw new Error((await response.json().catch(() => null))?.detail ?? `${path}: HTTP ${response.status}`)
  return response.json()
}

export const LOBBY_TYPES: Record<number, string> = { 0: 'Normal', 1: 'Practice', 7: 'Ranked' } // a league game is a practice lobby
export const GAME_MODES: Record<number, string> = {
  1: 'All Pick',
  2: 'Captains Mode',
  3: 'Random Draft',
  4: 'Single Draft',
  5: 'All Random',
  18: 'Ability Draft',
  22: 'All Pick',
  23: 'Turbo',
}

/** Game clock: 754 -> 12:34, -89 -> -1:29 (before the horn). */
export function clock(seconds: number): string {
  const s = Math.abs(seconds)
  return `${seconds < 0 ? '-' : ''}${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

export const percent = (part: number, whole: number) => (whole ? Math.round((100 * part) / whole) : 0)

/** Sort rows by a number each row yields; ties keep their order. */
export function sortedBy<T>(rows: T[], value: (row: T) => number, descending: boolean): T[] {
  return [...rows].sort((a, b) => (descending ? value(b) - value(a) : value(a) - value(b)))
}
