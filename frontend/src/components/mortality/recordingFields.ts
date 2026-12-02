/** OviCore Layers recording field catalogue.
 * This file does not modify persistence or require a new database table.
 * Only kind='recorded' fields are editable. Calculated/standard values are read-only.
 * Values are metric (birds, eggs, g, kg, L, mL, Celsius, percentage).
 */
export type RecordingFieldKind = 'recorded' | 'calculated' | 'standard';
export type RecordingFieldGroup = 'Bird numbers' | 'Egg production and quality' | 'Feed and water' | 'Bodyweight' | 'Environment and lighting' | 'Shed management' | 'Bird welfare';
export type RecordingField = {
  key: string;
  label: string;
  group: RecordingFieldGroup;
  kind: RecordingFieldKind;
  unit?: string;
  input?: 'number' | 'text' | 'time' | 'textarea';
  min?: number;
  max?: number;
  description?: string;
  layersOnly?: boolean;
};
export const RECORDING_FIELDS: readonly RecordingField[] = [
  // Bird numbers
  { key:'birds_housed',label:'Birds housed',group:'Bird numbers',kind:'recorded',unit:'birds',input:'number',min:0,description:'Normally recorded at flock placement; keep historical placements immutable.' },
  { key:'mortality',label:'Mortality',group:'Bird numbers',kind:'recorded',unit:'birds',input:'number',min:0 },
  { key:'culls',label:'Culls',group:'Bird numbers',kind:'recorded',unit:'birds',input:'number',min:0 },
  { key:'birds_in',label:'Birds transferred in',group:'Bird numbers',kind:'recorded',unit:'birds',input:'number',min:0 },
  { key:'birds_out',label:'Birds transferred out',group:'Bird numbers',kind:'recorded',unit:'birds',input:'number',min:0 },
  { key:'combined_losses',label:'Mortality + culls',group:'Bird numbers',kind:'calculated',unit:'birds' },
  { key:'cumulative_mortality',label:'Cumulative mortality',group:'Bird numbers',kind:'calculated',unit:'birds' },
  { key:'cumulative_culls',label:'Cumulative culls',group:'Bird numbers',kind:'calculated',unit:'birds' },
  { key:'closing_stock',label:'Closing stock',group:'Bird numbers',kind:'calculated',unit:'birds',description:'Opening stock + transfers in - transfers out - mortality - culls.' },
  // Egg production: keep seconds split disjoint and calculate their sum only once
  { key:'first_quality_eggs',label:'First quality eggs',group:'Egg production and quality',kind:'recorded',unit:'eggs',input:'number',min:0,layersOnly:true },
  { key:'seconds_cracked',label:'Seconds — cracked',group:'Egg production and quality',kind:'recorded',unit:'eggs',input:'number',min:0,layersOnly:true },
  { key:'seconds_dirty',label:'Seconds — dirty',group:'Egg production and quality',kind:'recorded',unit:'eggs',input:'number',min:0,layersOnly:true },
  { key:'seconds_pale',label:'Seconds — pale',group:'Egg production and quality',kind:'recorded',unit:'eggs',input:'number',min:0,layersOnly:true },
  { key:'seconds_other',label:'Seconds — other',group:'Egg production and quality',kind:'recorded',unit:'eggs',input:'number',min:0,layersOnly:true },
  { key:'floor_eggs',label:'Floor eggs',group:'Egg production and quality',kind:'recorded',unit:'eggs',input:'number',min:0,layersOnly:true },
  { key:'discarded_eggs',label:'Discarded eggs',group:'Egg production and quality',kind:'recorded',unit:'eggs',input:'number',min:0,layersOnly:true,description:'Record separately; do not add twice to seconds or total eggs.' },
  { key:'average_egg_weight_g',label:'Average egg weight',group:'Egg production and quality',kind:'recorded',unit:'g',input:'number',min:0,layersOnly:true },
  { key:'total_seconds',label:'Total seconds',group:'Egg production and quality',kind:'calculated',unit:'eggs',layersOnly:true },
  { key:'total_eggs',label:'Total eggs laid',group:'Egg production and quality',kind:'calculated',unit:'eggs',layersOnly:true },
  { key:'hda_pct',label:'Hen-day production',group:'Egg production and quality',kind:'calculated',unit:'%',layersOnly:true },
  { key:'egg_mass_g_per_bird',label:'Egg mass per bird per day',group:'Egg production and quality',kind:'calculated',unit:'g/bird/day',layersOnly:true },
  { key:'cumulative_discarded_eggs',label:'Cumulative discarded eggs',group:'Egg production and quality',kind:'calculated',unit:'eggs',layersOnly:true,description:'Running sum of recorded discarded eggs for the flock; available for comparison charts.' },
  { key:'breed_hda_pct',label:'Breed standard HDA',group:'Egg production and quality',kind:'standard',unit:'%',layersOnly:true },
  { key:'breed_egg_weight_g',label:'Breed standard egg weight',group:'Egg production and quality',kind:'standard',unit:'g',layersOnly:true },
  // Feed and water
  { key:'feed_kg',label:'Feed used',group:'Feed and water',kind:'recorded',unit:'kg',input:'number',min:0 },
  { key:'water_l',label:'Water used',group:'Feed and water',kind:'recorded',unit:'L',input:'number',min:0 },
  { key:'ration',label:'Ration',group:'Feed and water',kind:'recorded',input:'text' },
  { key:'feed_g_per_bird_day',label:'Feed intake',group:'Feed and water',kind:'calculated',unit:'g/bird/day' },
  { key:'water_ml_per_bird_day',label:'Water intake',group:'Feed and water',kind:'calculated',unit:'mL/bird/day' },
  { key:'water_feed_ratio',label:'Water/feed ratio',group:'Feed and water',kind:'calculated' },
  { key:'feed_per_dozen_kg',label:'Feed per dozen',group:'Feed and water',kind:'calculated',unit:'kg/doz',layersOnly:true },
  { key:'feed_conversion_ratio',label:'Egg mass FCR',group:'Feed and water',kind:'calculated',layersOnly:true },
  { key:'cumulative_feed_kg',label:'Cumulative feed',group:'Feed and water',kind:'calculated',unit:'kg' },
  { key:'breed_feed_g_per_bird_day',label:'Breed standard feed intake',group:'Feed and water',kind:'standard',unit:'g/bird/day' },
  { key:'breed_water_ml_per_bird_day',label:'Breed standard water intake',group:'Feed and water',kind:'standard',unit:'mL/bird/day' },
  // Bodyweight
  { key:'average_bodyweight_g',label:'Average bodyweight',group:'Bodyweight',kind:'recorded',unit:'g',input:'number',min:0 },
  { key:'bodyweight_evenness_pct',label:'Bodyweight evenness',group:'Bodyweight',kind:'recorded',unit:'%',input:'number',min:0,max:100 },
  { key:'breed_bodyweight_g',label:'Breed standard bodyweight',group:'Bodyweight',kind:'standard',unit:'g' },
  // Environment and lighting
  { key:'temperature_min_c',label:'Minimum temperature',group:'Environment and lighting',kind:'recorded',unit:'°C',input:'number' },
  { key:'temperature_max_c',label:'Maximum temperature',group:'Environment and lighting',kind:'recorded',unit:'°C',input:'number' },
  { key:'humidity_min_pct',label:'Minimum humidity',group:'Environment and lighting',kind:'recorded',unit:'%',input:'number',min:0,max:100 },
  { key:'humidity_max_pct',label:'Maximum humidity',group:'Environment and lighting',kind:'recorded',unit:'%',input:'number',min:0,max:100 },
  { key:'lighting_hours',label:'Lighting hours',group:'Environment and lighting',kind:'recorded',unit:'hours',input:'number',min:0,max:24 },
  { key:'lights_on',label:'Lights on',group:'Environment and lighting',kind:'recorded',input:'time' },
  { key:'lights_off',label:'Lights off',group:'Environment and lighting',kind:'recorded',input:'time' },
  // Shed management
  { key:'silo_weight_kg',label:'Silo weight',group:'Shed management',kind:'recorded',unit:'kg',input:'number',min:0 },
  { key:'grit_kg',label:'Grit supplied',group:'Shed management',kind:'recorded',unit:'kg',input:'number',min:0 },
  { key:'alfalfa_kg',label:'Alfalfa supplied',group:'Shed management',kind:'recorded',unit:'kg',input:'number',min:0 },
  { key:'straw_kg',label:'Straw supplied',group:'Shed management',kind:'recorded',unit:'kg',input:'number',min:0 },
  { key:'environment_notes',label:'Shed / environment notes',group:'Shed management',kind:'recorded',input:'textarea' },
  // Welfare
  { key:'feather_score_head_neck',label:'Feather score — head / neck',group:'Bird welfare',kind:'recorded',input:'number',min:0 },
  { key:'feather_score_back_vent',label:'Feather score — back / vent',group:'Bird welfare',kind:'recorded',input:'number',min:0 },
] as const;
export const RECORDING_GROUPS: readonly RecordingFieldGroup[] = ['Bird numbers','Egg production and quality','Feed and water','Bodyweight','Environment and lighting','Shed management','Bird welfare'];

/** For graphs and reports, data is ordered by flock and recording date, never calendar aggregate. */
export function cumulativeDiscardedEggs(daily: readonly { date: string; discarded_eggs: number | null | undefined }[]) {
  let running = 0;
  return [...daily].sort((a,b) => a.date.localeCompare(b.date)).map(row => {
    if (typeof row.discarded_eggs === 'number' && Number.isFinite(row.discarded_eggs) && row.discarded_eggs >= 0) running += row.discarded_eggs;
    return { date:row.date, cumulative_discarded_eggs:running };
  });
}
