'use client';
import { useMemo, useState } from 'react';
import { RECORDING_FIELDS, RECORDING_GROUPS, type RecordingField } from './recordingFields';

export type DailyRecordedValues = Record<string, number | string | null | undefined>;
/** Additive controlled section for the existing Daily House Card; parent owns validation and saving. */
export function DailyRecordingFields({ module, value, onChange, calculated = {}, standards = {}, disabled = false }:{
  module:'commercial'|'rearing'; value:DailyRecordedValues; onChange:(key:string,value:number|string|null)=>void;
  calculated?:DailyRecordedValues; standards?:DailyRecordedValues; disabled?:boolean;
}) {
  const [showDerived,setShowDerived] = useState(false);
  const fields = useMemo(()=>RECORDING_FIELDS.filter(f=>module==='commercial'||!f.layersOnly),[module]);
  const format = (value:number|string|null|undefined) => value===null||value===undefined ? '—' : String(value);
  const renderField = (field:RecordingField) => {
    const isInput = field.kind==='recorded';
    const raw = isInput ? value[field.key] : field.kind==='standard' ? standards[field.key] : calculated[field.key];
    const id=`daily-record-${field.key}`;
    return <label key={field.key} htmlFor={id} className="flex flex-col gap-1 text-xs text-slate-700">
      <span className="font-medium">{field.label}{field.unit ? ` (${field.unit})` : ''}</span>
      {isInput ? field.input==='textarea' ? (
        <textarea id={id} disabled={disabled} rows={2} value={format(raw)==='—'?'':format(raw)} onChange={e=>onChange(field.key,e.target.value)} className="rounded-md border border-amber-200 bg-amber-50 p-2 text-sm text-slate-900 disabled:opacity-50" />
      ) : (
        <input id={id} disabled={disabled} type={field.input==='number'?'number':field.input==='time'?'time':'text'} step={field.input==='number'?'any':undefined} min={field.min} max={field.max} value={raw??''}
          onChange={e=>{ const v=e.target.value; onChange(field.key,v===''?null:field.input==='number'?Number(v):v); }}
          className="min-w-0 rounded-md border border-amber-200 bg-amber-50 px-2 py-2 text-sm text-slate-900 disabled:opacity-50" />
      ) : <output id={id} className="rounded-md border border-slate-200 bg-slate-100 px-2 py-2 text-sm text-slate-600">{format(raw)}</output>}
    </label>;
  };
  return <section className="space-y-3" aria-label="Additional daily recording fields">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-base font-semibold text-slate-900">Additional daily recording</h2>
      <label className="flex items-center gap-2 text-xs text-slate-600"><input type="checkbox" checked={showDerived} onChange={e=>setShowDerived(e.target.checked)} /> Show calculated values and standards</label>
    </div>
    <p className="text-xs text-slate-500">Yellow = editable daily entry. Grey = calculated / breed-standard read-only. Values must be saved through the existing Daily House Card save action.</p>
    {RECORDING_GROUPS.map(group=>{
      const groupFields=fields.filter(f=>f.group===group && (f.kind==='recorded'||showDerived));
      return groupFields.length ? <details key={group} open={group==='Bird numbers'||group==='Egg production and quality'} className="rounded-lg border border-slate-200 bg-white p-3">
        <summary className="cursor-pointer text-sm font-semibold text-slate-800">{group}</summary>
        <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">{groupFields.map(renderField)}</div>
      </details> : null;
    })}
  </section>;
}
export default DailyRecordingFields;
