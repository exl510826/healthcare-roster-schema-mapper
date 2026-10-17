// Uses the bundled spreadsheet runtime. See backend/data/phase10/README.md.
import fs from 'node:fs/promises';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { createHash } from 'node:crypto';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const require = createRequire(path.join(root, '.local/phase10-artifacts/runtime.cjs'));
const { Workbook, SpreadsheetFile } = await import(pathToFileURL(require.resolve('@oai/artifact-tool')).href);
const dir = path.join(root, 'backend/data/phase10/fixtures');
await fs.mkdir(dir, { recursive: true });
function parseCSV(text) {
  const rows = []; let row = [], value = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') { if (quoted && text[i + 1] === '"') { value += '"'; i++; } else quoted = !quoted; }
    else if (c === ',' && !quoted) { row.push(value); value = ''; }
    else if (c === '\n' && !quoted) { row.push(value.replace(/\r$/, '')); rows.push(row); row = []; value = ''; }
    else value += c;
  }
  if (value || row.length) { row.push(value); rows.push(row); }
  return rows;
}
const [fields, ...csvRows] = parseCSV(await fs.readFile(path.join(root, 'specs/medicaid-provider-demographics-v1.csv'), 'utf8'));
const catalogue = csvRows.filter(row => row.length === fields.length).map(row => Object.fromEntries(fields.map((field, i) => [field, row[i]])));
const baseline = ['NPI','Medicaid Provider ID','Provider Type','Provider First Name','Provider Middle Name','Provider Last Name','Credentials','Organization Name','Tax ID','Gender','Taxonomy Code','Specialty','Accepting New Patients','Location ID','Address Type','Address Line 1','Address Line 2','City','State','Zip','County Code','Phone','Fax','Email','Medicaid Effective Date','Medicaid End Date','Enrollment Status','Application Date'];
const aliases = new Map(catalogue.flatMap(item => item.raw_alias_examples.split('|').map(alias => [alias.toLowerCase(), item])));
aliases.set('npi type 1', catalogue[0]);
aliases.set('prov fname', catalogue.find(i => i.lob_target === 'FirstName'));
aliases.set('prov lname', catalogue.find(i => i.lob_target === 'LastName'));
aliases.set('primary taxonomy', catalogue.find(i => i.lob_target === 'TaxonomyCode'));
aliases.set('practice zip', catalogue.find(i => i.lob_target === 'ZipCode'));
const semantic = ['National Prov Identifier','Servicing Provider Given Name','Provider Practice Postal','Medicaid Participation Begin Dt'];
semantic.forEach((alias, i) => aliases.set(alias.toLowerCase(), catalogue.find(item => item.lob_target === ['NPI','FirstName','ZipCode','MedicaidEffectiveDate'][i])));
const meta = ['Vendor_Comments','Internal_Load_Batch','Source_Record_Hash','Upload_Timestamp','Source_File_Row_Number'];
const specs = [
 ['baseline','TX_R1001_Aetna_20261001T090000',baseline],
 ['tier_0','FL_R9001_Molina_20261015T090000',baseline],
 ['tier_1','TX_R1001_Aetna_20261020T090000',[...baseline.filter(h => h !== 'Fax').reverse(),'Vendor_Comments']],
 ['tier_2','OH_R8001_CareSource_20261021T090000',[...baseline.slice(10),...baseline.slice(0,10),'Vendor_Comments']],
 ['tier_3','CA_R7001_HealthNet_20261022T090000',['Npi Type 1','Prov FName','Prov LName','Primary Taxonomy','Practice Zip','Source_System','Record_Sequence']],
 ['semantic','NY_R6001_Fidelis_20261023T090000',semantic],
 ['no_mapping','TX_R5001_Aetna_20261024T090000',meta],
];
function values(i, state) {
 const locations = {TX:['Austin','78701'],FL:['Tallahassee','32301'],OH:['Columbus','43215'],CA:['Sacramento','95814'],NY:['Holtsville','00501']};
 const [city, zip] = locations[state];
 return {NPI:String(1000+i).padStart(10,'0'), MedicaidProviderID:String(500+i).padStart(9,'0'), ProviderType:i%3?'Individual':'Group', FirstName:['Mira','Arun','Leah','Owen','Nora'][i%5], MiddleName:i%2?'J':'', LastName:`Synthetic${String(i+1).padStart(3,'0')}`, Credentials:i%3?'MD':'', OrganizationName:i%3?'':`Synthetic Clinic ${i+1}`, TaxID:String(2000+i).padStart(9,'0'), Gender:i%2?'F':'M', TaxonomyCode:'207Q00000X', Specialty:'Family Medicine', AcceptingNewPatients:i%2?'Y':'N', LocationID:String(i+1).padStart(5,'0'), AddressType:'Practice', AddressLine1:`${100+i} Synthetic Way`, AddressLine2:i%4?'':`Suite ${i+1}`, City:city, State:state, ZipCode:zip, CountyCode:'001', Phone:`555-010-${String(i).padStart(4,'0')}`, Fax:`555-011-${String(i).padStart(4,'0')}`, Email:`provider${i+1}@example.test`, MedicaidEffectiveDate:'2025-01-01', MedicaidEndDate:'', EnrollmentStatus:'Active', ApplicationDate:'2024-11-15'};
}
function matrix(headers, state, count) { return [headers, ...Array.from({length:count}, (_,i) => { const row = values(i,state); return headers.map(h => aliases.has(h.toLowerCase()) ? row[aliases.get(h.toLowerCase()).lob_target] ?? '' : h === 'Source_File_Row_Number' || h === 'Record_Sequence' ? String(i+1) : h === 'Upload_Timestamp' ? '2026-10-24T09:00:00Z' : `synthetic-${h}-${i+1}`); })]; }
function column(n) { let s=''; for (;n;n=Math.floor((n-1)/26)) s=String.fromCharCode(65+(n-1)%26)+s; return s; }
function csv(matrix) { return matrix.map(row => row.map(v => `"${String(v).replaceAll('"','""')}"`).join(',')).join('\r\n')+'\r\n'; }
const fixtures=[];
for (const [scenario, suffix, headers] of specs) {
 const data=matrix(headers,suffix.slice(0,2),45), wb=Workbook.create(), sheet=wb.worksheets.add('Providers');
 const last=column(headers.length);
 sheet.getRange(`A1:${last}46`).values=data;
 sheet.getRange(`A1:${last}46`).setNumberFormat('@');
 sheet.getRange(`A1:${last}46`).format.font={name:'Arial',size:10};
 sheet.getRange(`A1:${last}46`).format.columnWidth=23;
 sheet.getRange(`A1:${last}1`).format={fill:'#153B50',font:{bold:true,color:'#FFFFFF'},wrapText:true,rowHeight:38};
 sheet.freezePanes.freezeRows(1); sheet.showGridLines=false;
 const readme=wb.worksheets.add('ReadMe');
 readme.getRange('A1:B6').values=[['SYNTHETIC TEST DATA','Phase 10 certification'],['Scenario',scenario],['Rows','45 fictitious providers; no real records'],['Identifiers','NPI-like values are synthetic test identifiers, not verified real NPIs.'],['Privacy','555 phones, example.test emails and fictitious addresses. Do not submit real PHI.'],['Schema','MEDICAID_PROVIDER_DEMOGRAPHICS_V1; proprietary output names, not literal T-MSIS names.']];
 readme.getRange('A1:B6').format.columnWidth=70; readme.getRange('A1:B6').format.wrapText=true;
 wb.recalculate();
 const filename=`MEDICAID_${suffix}.xlsx`; const out=await SpreadsheetFile.exportXlsx(wb); await out.save(path.join(dir,filename));
 if (scenario==='baseline') {
   const preview=await wb.render({sheetName:'Providers',range:'A1:H6',scale:1,format:'png'});
   await fs.writeFile(path.join(root,'.local/phase10-artifacts/baseline-preview.png'),new Uint8Array(await preview.arrayBuffer()));
   console.log(await wb.inspect({kind:'region',sheetId:'Providers',range:'A1:C3',maxChars:1200}));
   await fs.writeFile(path.join(dir,filename.replace('.xlsx','.csv')),csv(data),'utf8');
 }
 const content=await fs.readFile(path.join(dir,filename));
 fixtures.push({scenario,filename,row_count:45,sha256:createHash('sha256').update(content).digest('hex'),columns:headers.map(raw_col=>({raw_col,standardized_col_name:aliases.get(raw_col.toLowerCase())?.standardized_col_name??null,lob_target:aliases.get(raw_col.toLowerCase())?.lob_target??null}))});
 console.log(`${scenario}: ${filename} (${headers.length} columns, 45 rows)`);
}
for(const count of [250,1000]) await fs.writeFile(path.join(dir,`MEDICAID_TX_PERF${count}_Synthetic_20261025T090000.csv`),csv(matrix(baseline,'TX',count)),'utf8');
await fs.writeFile(path.join(dir,'manifest.json'),JSON.stringify({output_schema_id:'MEDICAID_PROVIDER_DEMOGRAPHICS_V1',synthetic:true,catalogue,fixtures},null,2)+'\n','utf8');
