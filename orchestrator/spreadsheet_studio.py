"""Private CSV/XLSX analysis and workbook export. No external connections."""
import base64,csv,io,json,sys,zipfile,decimal,re
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,PatternFill
from openpyxl.utils import get_column_letter
D=decimal.Decimal
MAX_ROWS=3000
MAX_COLS=60
def number(value):
    if isinstance(value,bool) or value is None or str(value).strip()=='':return None
    s=str(value).strip().replace('$','').replace(',','')
    if s.startswith('(') and s.endswith(')'):s='-'+s[1:-1]
    try:
        n=D(s)
        return n if n.is_finite() and abs(n)<=D('1000000000000') else None
    except decimal.InvalidOperation:return None
def safe_cell(ws,row,col,value):
    cell=ws.cell(row,col,value)
    if isinstance(value,str):cell.data_type='s'
def rows_from(p):
    if p.get('xlsx'):
        raw=base64.b64decode(p['xlsx'],validate=True)
        if len(raw)>700000:raise ValueError('Workbook exceeds local upload limit.')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist())>400 or sum(i.file_size for i in z.infolist())>20_000_000:raise ValueError('Workbook is too large after decompression.')
            if any('vbaProject' in i.filename or 'externalLinks/' in i.filename for i in z.infolist()):raise ValueError('Macros and external workbook links are not supported.')
        w=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
        try:
            sheet=p.get('sheet') or w.sheetnames[0]
            if sheet not in w.sheetnames:raise ValueError('Unknown sheet.')
            s=w[sheet]
            if s.max_column and s.max_column>MAX_COLS or s.max_row and s.max_row>MAX_ROWS+1:raise ValueError('Use up to 3,000 rows and 60 columns.')
            vals=list(s.iter_rows(max_row=min(s.max_row or MAX_ROWS+1,MAX_ROWS+1),max_col=min(s.max_column or MAX_COLS,MAX_COLS),values_only=True))
            return [['' if x is None else str(x) for x in row] for row in vals],sheet,w.sheetnames
        finally:w.close()
    text=str(p.get('csv',''))
    if len(text)>600000:raise ValueError('CSV too large.')
    vals=list(csv.reader(io.StringIO(text)))
    return vals,'CSV',['CSV']
def create_workbook(headers,rows,summary,ledger):
    w=Workbook();s=w.active;s.title='Source Data'
    for i,row in enumerate([headers]+rows,1):
        for j,v in enumerate(row,1):
            n=number(v) if i>1 and re.fullmatch(r'[-+]?\d+(?:\.\d+)?',str(v)) and not (str(v).startswith('0') and len(str(v))>1 and '.' not in str(v)) else None
            safe_cell(s,i,j,float(n) if n is not None else str(v))
    t=w.create_sheet('QA Summary');t.append(['Metric','Value'])
    for key,value in summary.items():safe_cell(t,t.max_row+1,1,key);safe_cell(t,t.max_row,2,str(value))
    if ledger:
        l=w.create_sheet('Profit Ledger');l.append(['SKU','Quantity','Sale total','Cost total','Fee total','Shipping total','Net profit'])
        for i,v in enumerate(ledger,2):
            safe_cell(l,i,1,v[0])
            for col,n in enumerate(v[1:],2):l.cell(i,col,float(n))
            l.cell(i,7,f'=C{i}-D{i}-E{i}-F{i}')
        end=len(ledger)+1
        l.cell(end+1,1,'TOTAL')
        for col in range(2,8):
            letter=get_column_letter(col);l.cell(end+1,col,f'=SUM({letter}2:{letter}{end})')
        for row in l.iter_rows(min_row=2,min_col=3,max_col=7):
            for c in row:c.number_format='"$"#,##0.00;[Red]("$"#,##0.00)'
    for sheet in w:
        sheet.freeze_panes='A2'
        for c in sheet[1]:c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='234B34')
        for col in range(1,min(sheet.max_column,MAX_COLS)+1):
            length=max((len(str(sheet.cell(i,col).value or '')) for i in range(1,min(sheet.max_row,100)+1)),default=12)
            sheet.column_dimensions[get_column_letter(col)].width=min(46,max(14,length+2))
        if sheet.max_row>1:sheet.auto_filter.ref=sheet.dimensions
    out=io.BytesIO();w.save(out);return base64.b64encode(out.getvalue()).decode()
def run(p):
    if p.get('operation')=='template':
        headers=['sku','quantity','sale_total','cost_total','fee_total','shipping_total']
        return {'filename':'sales-inventory-template.xlsx','xlsx':create_workbook(headers,[],{'Instructions':'Enter total amounts per row (not per-unit), one transaction or lot per row. Enter explicit zero where appropriate.'},[]),'status':'Blank Excel template ready.'}
    vals,sheet,available=rows_from(p)
    vals=[r for r in vals if any(str(x).strip() for x in r)]
    if len(vals)<2 or len(vals)>MAX_ROWS+1:raise ValueError('Include headers and 1–3,000 non-empty data rows.')
    headers=[str(x).strip() for x in vals[0]]
    if not all(headers) or len(headers)>MAX_COLS or len(set(h.casefold() for h in headers))!=len(headers):raise ValueError('Headers must be nonempty and unique; max 60 columns.')
    if any(len(r)!=len(headers) for r in vals[1:]):raise ValueError('All rows must match header column count.')
    rows=vals[1:];columns=[]
    for i,h in enumerate(headers):
        nonempty=[r[i] for r in rows if str(r[i]).strip()]
        nums=[number(v) for v in nonempty]
        numeric=bool(nonempty) and all(n is not None for n in nums) and not any(x in h.lower() for x in ('sku','id','zip','phone','number','year','code','cert'))
        columns.append({'name':h,'populated':len(nonempty),'blank':len(rows)-len(nonempty),'numeric_sum':str(sum(nums,D(0))) if numeric else None})
    summary={'Rows':len(rows),'Columns':len(headers),'Worksheet':sheet}
    lookup={h.lower():i for i,h in enumerate(headers)};ledger=[];rejected=[]
    req=['sku','quantity','sale_total','cost_total','fee_total','shipping_total']
    if all(x in lookup for x in req):
        for i,r in enumerate(rows,2):
            sku=str(r[lookup['sku']]).strip();n=[number(r[lookup[h]]) for h in req[1:]]
            if not sku or any(v is None or v<0 for v in n) or n[0]<=0 or n[0]!=n[0].to_integral_value():rejected.append(i);continue
            ledger.append([sku]+n)
        totals=[sum((r[i] for r in ledger),D(0)) for i in range(1,6)]
        q,sale,cost,fee,shipping=totals
        summary.update({'Eligible rows':len(ledger),'Rejected rows':len(rejected),'Quantity':str(q),'Gross sales':str(sale),'Cost basis':str(cost),'Fees':str(fee),'Shipping':str(shipping),'Net profit':str(sale-cost-fee-shipping)})
    summary['QA']='Exact Decimal totals; source text preserved; no missing expenses assumed. Formula inputs are never executed. Excel cached values only on import.'
    return {'summary':summary,'columns':columns,'rejected_row_numbers':rejected[:100],'sheets':available,'filename':'apple-dapple-spreadsheet-report.xlsx','xlsx':create_workbook(headers,rows,summary,ledger),'status':'Local analysis complete. Review source and rejected rows before relying on totals.'}
if __name__=='__main__':
    try:print(json.dumps(run(json.load(sys.stdin))))
    except Exception as e:print(json.dumps({'error':str(e)[:400]}));sys.exit(1)
