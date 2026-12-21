"""In-process checks on reviewed local outputs. No commands from manifests or cards."""
from pathlib import Path
from io import BytesIO
import json
import hashlib
import zipfile
from . import receipts
from .selection import select

def _hash(blob):
    return hashlib.sha256(blob).hexdigest()

def _cards():
    return json.loads(Path(__file__).with_name('contracts.json').read_bytes())

def _check(ok, reason):
    if not ok:
        raise ValueError(reason)

def plan(question='', manifests=None, names=()):
    result=[]
    for x in select(question,manifests,names):
        mode='receipt_only' if x.get('mode')=='native' else 'host_required'
        if x['id'] in (62,65,66,67):
            mode='compare'
        result.append(dict(x,portable_mode=mode))
    return result

def check_receipt(tool, data):
    """Validate content only. Input must be the original reviewed JSON/JSONL bytes."""
    _check(type(tool) is int and _cards()[str(tool)].get('mode')=='native','not a receipt contract')
    _check(isinstance(data,bytes) and 0<len(data)<=512000,'invalid receipt size')
    try:
        if tool in (39,40,41):
            value=receipts.build_receipt(tool,[json.loads(line) for line in data.splitlines() if line.strip()])
        elif tool in (3,6,11,12,13,14,15,16,20):
            value=receipts.native(tool,json.loads(data))
        else:
            value=receipts.parse_receipt(tool,json.loads(data))
        _check(value is not None,'empty result')
    except Exception as err:
        raise ValueError('invalid or unsupported receipt') from err
    return dict(tool=tool,status='receipt_only',sha256=_hash(data),observed=value,origin_verified=False)

def _file(path):
    p=Path(path).absolute()
    _check(p.resolve()==p and p.is_file() and 0<p.stat().st_size<=12582912,'ordinary small file required')
    return p.read_bytes()

def _office(data):
    with zipfile.ZipFile(BytesIO(data)) as package:
        entries=package.infolist()
        _check(0<len(entries)<1500 and sum(x.file_size for x in entries)<24*1024**2,'archive size')
        _check(len(set(package.namelist()))==len(entries),'duplicate entry')
        for name in package.namelist():
            _check('vbaproject' not in name.lower() and 'externallinks/' not in name.lower(),'active content')
            if name.endswith(('.xml','.rels')):
                text=package.read(name)
                _check(b'<!DOCTYPE' not in text and b'<!ENTITY' not in text and b'\0' not in text,'unsupported XML')

def _read(data,tool):
    if tool in (66,67):
        _office(data)
    if tool==66:
        from openpyxl import load_workbook
        for cache in (False,True):
            book=load_workbook(BytesIO(data),read_only=True,data_only=cache,keep_links=False)
            try:
                _check(0<len(book.worksheets)<=20,'worksheet count')
                for sheet in book.worksheets:
                    _check(0<(sheet.max_row or 0)*(sheet.max_column or 0)<=50000,'sheet dimensions')
                    yield [sheet.title,cache,[[[c.data_type,c.value,c.number_format] for c in row] for row in sheet.rows]]
            finally:
                book.close()
    elif tool==67:
        from pptx import Presentation
        slides=Presentation(BytesIO(data)).slides
        _check(0<len(slides)<=100,'slide count')
        for slide in slides:
            items=[]
            for s in slide.shapes:
                item=[s.shape_type.value,s.left,s.top,s.width,s.height,s.text if s.has_text_frame else None]
                if s.has_chart:
                    chart=s.chart
                    item.extend([str(chart.chart_type),[v.label for v in chart.plots[0].categories],
                                 [[v.name,list(v.values)] for v in chart.series]])
                items.append(item)
            yield items
    elif tool==65:
        import pymupdf
        with pymupdf.open(stream=data,filetype='pdf') as doc:
            _check(not doc.needs_pass and 0<len(doc)<=100,'page count')
            for page in doc:
                box=page.rect
                _check(0<box.width<=4000 and 0<box.height<=4000,'page size')
                yield [list(box),_hash(page.get_pixmap().samples)]
    elif tool==62:
        from PIL import Image
        with Image.open(BytesIO(data),formats=['PNG','JPEG','WEBP']) as im:
            _check(im.width*im.height<=10000000 and getattr(im,'n_frames',1)==1,'image size')
            yield [im.size,_hash(im.convert('RGBA').tobytes())]

def _export_tool(ext):
    return {'.xlsx':66,'.pptx':67,'.pdf':65,'.png':62,'.jpg':62,'.jpeg':62,'.webp':62}[ext]


def _compare_bytes(tool, blobs):
    scope={66:'sheet names, cell types, formats, values, formulas and existing caches; no recalculation',
           67:'text, geometry, first plot categories and chart series; no master or appearance',
           65:'page size and 72 dpi rendering only',62:'single-frame decoded RGBA'}[tool]
    pins=[]
    units=[]
    for data in blobs:
        pins.append(_hash(data))
        units.append([_hash(json.dumps(row,default=str,allow_nan=False).encode()) for row in _read(data,tool)])
    _check(all(units),'empty export')
    x,y=units
    differences=[n+1 for n in range(max(len(x),len(y))) if x[n:n+1]!=y[n:n+1]]
    return dict(tool=tool,inputs=pins,scope=scope,match=not differences,different_units=differences,
                status='compared',adoption_verified=False)

def compare(left,right):
    """Compare two distinct, small, caller-reviewed exports. Never evaluates formulas."""
    a,b=Path(left),Path(right)
    ext=a.suffix.lower()
    _check(ext==b.suffix.lower() and not a.samefile(b),'need distinct files with same format')
    report=_compare_bytes(_export_tool(ext), (_file(a),_file(b)))
    _check(report['inputs']==[_hash(_file(x)) for x in (a,b)],'changing export')
    return report

def audit(left,right,record):
    current=compare(left,right)
    _check(current==record,'comparison or file changed')
    return current
