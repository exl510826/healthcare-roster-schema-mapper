import { expect, it } from 'vitest';
import { approvalReadiness } from '../src/ApprovalExplanation';
import type { SourceHeader } from '../src/ingestionApi';
import type { Governance } from '../src/policyApi';
import type { BulkRow, SheetRun } from '../src/sheetWorkflowApi';
const row = (id: string): BulkRow => ({ source_header_id:id, standardized_col_id:'npi', lob_target_id:'target', status:'draft', decision_kind:'mapping', tier_used:'jev', reasoning_summary:'Matched', processing_status:'done', candidates:[], provenance_json:{} });
const rows=[row('a'),row('b')];
const headers=[{source_header_id:'a',column_letter:'A',raw_header:'National Identifier'}, {source_header_id:'b',column_letter:'I',raw_header:'Federal Identifier'}] as SourceHeader[];
const run={run_id:'run',status:'draft',rows,metrics:{total:2,processed:2,unresolved:0}} as SheetRun;
const check = (id: string, guardrails: Governance['guardrails'] = []): Governance => ({source_header_id:id,guardrails,policy_version_id:'policy',policy_outcome:'needs_review',raw_confidence:null,calibrated_confidence:null,confidence_reason:'Human review'});
const args={run,rows,headers,canonicalNames:{npi:'PROVIDER_NPI'},checks:[check('a'),check('b')],validationLoaded:true,validationError:'',busy:'',dirty:false,processing:false,stale:false,reviewer:'reviewer'};
const duplicate={rule_id:'duplicate_canonical',rule_version:'1',result:'review' as const,reason_summary:'Multiple headers',overrideable:true};
it('names each duplicate selection and its actual peer without treating model scores as blockers',()=>{
 const result=approvalReadiness({...args,checks:[check('a',[duplicate]),check('b',[duplicate])]});
 expect(result.disabled).toBe(true);expect(result.columns).toHaveLength(2);
 expect(result.columns[0].reasons[0]).toContain('PROVIDER_NPI is also selected for I: Federal Identifier');
 expect(result.columns[1].reasons[0]).toContain('A: National Identifier');
});
it('informational reviews and completed overrides do not disable approval or highlight columns',()=>{
 const info={...duplicate,rule_id:'datatype_compatibility',overrideable:false};
 const result=approvalReadiness({...args,checks:[check('a',[info]),check('b',[{...duplicate,result:'pass'}])]});
 expect(result).toMatchObject({disabled:false,columns:[],messages:[]});
});
it('shows the exact hard-block reason and never suggests overriding a hard rule',()=>{
 const result=approvalReadiness({...args,checks:[check('a',[{...duplicate,rule_id:'lob_applicability',result:'block',reason_summary:'Target is not permitted for this output.'}]),check('b')]});
 expect(result.columns[0].reasons[0]).toContain('Target is not permitted for this output.');
 expect(result.columns[0].reasons[0]).not.toContain('intentional');
});
it.each([
 [{busy:'Saving draft…'},'Saving draft…'],
 [{processing:true,run:{...run,status:'running'}},'Mapping is running'],
 [{stale:true},'latest version in Map Columns'],
 [{dirty:true},'Save Draft to check your latest changes'],
 [{reviewer:'  '},'Enter a reviewer name'],
 [{validationLoaded:false},'Checking the saved mapping'],
 [{validationError:'Database unavailable.'},'Validation could not finish: Database unavailable.'],
])('explains each disabled global state: %s',(changes,reason)=>{
 const result=approvalReadiness({...args,...changes});
 expect(result.disabled).toBe(true);expect(result.messages.join(' ')).toContain(reason);
});
it('rejects incomplete, duplicate or wrong-header validation even when row counts match',()=>{
 for(const checks of [[check('a')],[check('a'),check('a')],[check('a'),check('other')]]){
  const result=approvalReadiness({...args,checks});
  expect(result.disabled).toBe(true);expect(result.retryValidation).toBe(true);expect(result.messages.join(' ')).toContain('Validation is incomplete');
 }
});
it('highlights unresolved decisions and errors, even when the list is filtered elsewhere',()=>{
 const result=approvalReadiness({...args,rows:[{...rows[0],status:'needs_review',decision_kind:null,standardized_col_id:null,error:'Qwen reached its time limit.'},rows[1]],run:{...run,metrics:{...run.metrics,unresolved:1}}});
 expect(result.columns[0].reasons.join(' ')).toContain('Qwen reached its time limit.');
 expect(result.columns[0].reasons.join(' ')).toContain('Choose a standard column or NO_VALID_MAPPING');
 expect(result.messages.join(' ')).toContain('1 column(s)');
});
it('does not present last-saved policy errors as if they apply to unsaved choices',()=>{
 const result=approvalReadiness({...args,dirty:true,checks:[check('a',[duplicate]),check('b',[duplicate])]});
 expect(result.disabled).toBe(true);expect(result.columns).toEqual([]);
 expect(result.messages.join(' ')).toContain('Previous saved validation results are hidden');
});
