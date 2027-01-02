#!/usr/bin/env python3
import argparse, json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
import pytesseract
from pytesseract import Output

from imgutil import crop_for_ocr, paper_color
from deskew import deskew_page, correction_matrix, apply_correction
from illustrations import detect_illustrations, mask_box, edge_margins, page_ignore_margins
from scale import estimate_scale
import areas
import contents
import nonstandard
import initials
import scan_settings
import log
import typeface
import vertical


def load_rgb(path):
    im = Image.open(path).convert('RGB')
    return np.array(im)


def scan_dpi(path):
    """The resolution stored in the scan (vertical), or None."""
    with Image.open(path) as im:
        dpi = im.info.get('dpi')
    return float(dpi[1]) if dpi else None


FOLD_STRIPS = 48    # flat strips over the height of the scan that vote for the fold


def detect_gutter(rgb):
    """x of the fold of an open spread.

    Brightness alone does not tell the fold: a photo is darker than any gutter shadow, and a page that curves into the
    light makes the fold brighter than the paper.  What only the fold has is a narrow dark line, or a step between two
    brightness levels, that runs the *whole height* of the book.  So the scan is cut into flat strips, each strip says
    where it has a line or a step (capped: a strong edge counts no more than a clear one), and the column that most
    strips agree on is the fold.  The edge of a photo or a text column lacks the strips above and below it.
    Distances are fractions of the scan's width, contrasts fractions of the paper's brightness.
    """
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    ys = np.linspace(0, h, FOLD_STRIPS + 1).astype(int)
    strips = np.array([np.median(gray[a:b], axis=0) for a, b in zip(ys, ys[1:])]).astype(np.float32)
    strips = cv2.GaussianBlur(strips, (0, 0), sigmaX=max(1.0, w / 1500), sigmaY=.01)
    paper = float(np.percentile(strips, 75))
    on_book = np.median(strips, axis=1) > .6 * paper        # not the table above and below the book
    if on_book.any():
        strips = strips[on_book]

    line = cv2.morphologyEx(strips, cv2.MORPH_CLOSE, np.ones((1, int(w * .012) | 1), np.uint8)) - strips
    d = max(2, int(w * .004))
    level = cv2.blur(strips, (d, 1))
    step = np.zeros_like(strips)
    step[:, d:-d] = np.abs(level[:, 2 * d:] - level[:, :-2 * d])

    tilt = max(1, int(w * .002))                            # the fold may lean a little: neighbouring columns count too

    def agreement(signal):
        votes = np.clip(signal / (.03 * paper), 0, 1)
        votes = cv2.dilate(votes, np.ones((1, 2 * tilt + 1), np.uint8))
        return cv2.GaussianBlur(votes.mean(axis=0).reshape(1, -1), (0, 0), tilt).ravel()

    a, b = int(w * .3), int(w * .7)                         # the book need not lie in the middle of the scan ...
    centred = 1 - .3 * np.abs(np.arange(w) / w - .5) / .2   # ... but of two equal candidates the central one wins
    x = a + int(np.argmax((agreement(np.maximum(line, step)) * centred)[a:b]))

    # The exact place: the dark line if there is one, else the middle of the step.
    a, b = max(0, x - int(w * .015)), min(w, x + int(w * .015) + 1)
    lines = agreement(line)[a:b]
    if lines.max() >= .5:
        return a + int(np.argmax(lines))
    return a + int(np.argmax(cv2.GaussianBlur(step.mean(axis=0).reshape(1, -1), (0, 0), tilt).ravel()[a:b]))


def split_page(rgb, layout):
    """Pages of one scan: ``spread`` (split at the gutter), ``page`` (one whole page)
    or ``crop`` (part of a page; no physical edges, so edge margins are tiny)."""
    if layout == 'spread':
        return split_spread(rgb)
    return [('P' if layout == 'page' else 'C', rgb, 0)]


def split_spread(rgb):
    h, w = rgb.shape[:2]
    gutter = detect_gutter(rgb)
    left = rgb[:, :gutter]
    right = rgb[:, gutter:]
    return [("L", left, 0), ("R", right, gutter)]


OUTER_MARGIN = 65   # px: physical book edge / table on the outer side of a page
INNER_MARGIN = 10   # px: gutter side. Text on the right-hand page starts only ~60 px
                    # from the gutter, so a symmetric 65 px margin clipped the first
                    # letters of every line (hen/var/ceit/lelt in the sample scans).


def page_margins(side):
    """(left, right) ink-ignore margins for a page of the given side."""
    return (OUTER_MARGIN, INNER_MARGIN) if side == 'L' else (INNER_MARGIN, OUTER_MARGIN)


def merge_overlapping_boxes(boxes):
    """Merge coarse text boxes whose areas overlap.

    The one-pass merge above is order dependent and left overlapping boxes. Each
    box is OCR'd on its own, so overlapping boxes produced duplicate (and
    slightly different) copies of the same lines.
    """
    boxes=[{'bbox':list(b['bbox'])} for b in boxes]
    changed=True
    while changed:
        changed=False
        for i in range(len(boxes)):
            for j in range(i+1,len(boxes)):
                a,b=boxes[i]['bbox'],boxes[j]['bbox']
                if min(a[2],b[2])>max(a[0],b[0]) and min(a[3],b[3])>max(a[1],b[1]):
                    boxes[i]['bbox']=[min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])]
                    boxes.pop(j); changed=True; break
            if changed: break
    boxes.sort(key=lambda z:(z['bbox'][1],z['bbox'][0]))
    return boxes


def thin_line(mask):
    """True when the ink of a short region lies in a hairline: 85 % of it in 2 rows.  Letters - also small, letter-spaced
    capitals whose tops are cut off by a figure's mask - spread their ink over at least 4-5 rows (2 rows hold < 50 %)."""
    rows=(mask>0).sum(axis=1).astype(float)
    if rows.sum()==0 or len(rows)<2:
        return False
    band=np.convolve(rows,np.ones(2),'valid')
    return band.max()>=0.85*rows.sum()


def detect_text_regions(rgb, lang='deu', side='L', exclude=(), margins=None):
    """Find coarse printed-text blocks, then OCR each block.

    Morphological grouping is much more stable for this book than grouping
    individual Tesseract lines: a whole paragraph/column becomes one region.
    """
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    bw=cv2.adaptiveThreshold(gray,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY_INV,41,15)
    h,w=gray.shape

    # Ignore the physical book edge and the gutter shadow, side-aware.
    ml,mt,mr,mb=margins or edge_margins(side)
    bw[:mt,:]=0; bw[-mb:,:]=0; bw[:,:ml]=0; bw[:,-mr:]=0
    # Illustrations were found first and are masked out: their fragments must
    # never become text regions (and never reach OCR or translation).
    for ex1,ey1,ex2,ey2 in exclude:
        bw[max(0,ey1):ey2,max(0,ex1):ex2]=0
    bw_raw=bw.copy()
    # Connect characters into lines and nearby lines into paragraph-sized blocks.
    bw=cv2.morphologyEx(bw,cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_RECT,(21,3)))
    grouped=cv2.dilate(bw,cv2.getStructuringElement(cv2.MORPH_RECT,(7,13)))
    raw=bw_raw
    n,labels,stats,_=cv2.connectedComponentsWithStats(grouped,8)
    candidates=[]
    for i in range(1,n):
        x,y,ww,hh,area=stats[i]
        if area < 600 or ww < 100 or hh < 12:
            continue
        if x+ww < 40 or x > w-40:
            continue
        if hh <= 30 and thin_line(raw[y:y+hh,x:x+ww]):
            continue                    # a hairline (a crease, a scanner line, a rule), not a line of text
        # Printed text blocks have modest dark-pixel density. Very dense regions
        # are more likely photographs and are handled separately.
        density=float(np.mean(gray[y:y+hh,x:x+ww] < 170))
        if density > .28:
            continue
        candidates.append((x,y,ww,hh,density))

    # Merge candidates that are clearly parts of one text flow.
    candidates.sort(key=lambda z:(z[1],z[0]))
    merged=[]
    for c in candidates:
        x,y,ww,hh,d=c; x2=x+ww; y2=y+hh
        merged_into=False
        for j,m in enumerate(merged):
            mx1,my1,mx2,my2=m['bbox']
            horiz_overlap=max(0,min(mx2,x2)-max(mx1,x)) / max(1,min(mx2-mx1,ww))
            # same column / nearby text blocks
            if horiz_overlap>.35 and y <= my2+28 and y2 >= my1:
                merged[j]['bbox']=[min(mx1,x),min(my1,y),max(mx2,x2),max(my2,y2)]
                merged_into=True; break
        if not merged_into:
            merged.append({'bbox':[x,y,x2,y2]})

    merged=merge_overlapping_boxes(merged)
    regions=[]
    paper=paper_color(rgb)
    for idx,r in enumerate(merged,1):
        x1,y1,x2,y2=r['bbox']
        crop,_=crop_for_ocr(rgb,r['bbox'],context=10,pad=24,color=paper)
        # psm 6 works well for paragraph/title blocks; preserve line breaks via TSV.
        text=typeface.clean(pytesseract.image_to_string(crop,lang=lang,config='--psm 6').strip(),lang)
        data=pytesseract.image_to_data(crop,lang=lang,config='--psm 6',output_type=Output.DICT)
        hs=[]; confs=[]
        for i,t in enumerate(data['text']):
            if t.strip() and data['conf'][i] != '-1':
                confs.append(float(data['conf'][i])); hs.append(int(data['height'][i]))
        avg_h=float(np.median(hs)) if hs else 0
        avg_conf=sum(confs)/len(confs) if confs else 0
        regions.append({'id':idx,'type':'text_candidate','bbox':[x1,y1,x2,y2],
                        'ocr_confidence':round(avg_conf,1),'ocr_line_height':round(avg_h,1),'text':text})
    return regions

def process_page(rgb, side, x_offset, lang, edge_margin='auto', full=None, f=1.0, marked=(), kind='', spaced=True):
    """-> (regions, ignore margins, contents, initials): ``contents`` is ``None`` or what ``contents.detect`` found; such a page has
    no text regions, stage 2 reads its entries.  ``full``: a function giving the full-resolution page (``f`` x this one).
    ``marked``: areas marked by hand (``areas.on_page``): the analysis does not see them, they are added as they are, except invalid ones.
    ``kind``: the page type set by hand; ``spaced``: look for lines with the letters far apart (``areas.find_spaced``).  On a ``contents`` page areas can say what belongs to one entry."""
    seen, every = (rgb, full), marked
    marked, invalid = areas.split(marked)
    groups = [a for a in marked if a['kind'] == 'text' and a.get('role', '') in ('', 'entry', 'heading')] if kind == 'contents' else []
    marked = [dict(a, role='') if a.get('role') == 'entry' else a for a in marked if a not in groups]
    if marked:
        rgb = areas.paint_over(rgb, marked)
        if full:
            whole = full
            full = lambda: areas.paint_over(whole(), marked, f)
    drawn = rgb                                 # a picture is looked for with the invalid areas in place: text taken from it would change it
    if invalid:
        rgb = areas.paint_over(rgb, invalid)
        if full:
            valid = full
            full = lambda: areas.paint_over(valid(), invalid, f)
    # the stacked page edges at the outer side of a thick book can be wider than the fixed margin
    margins = page_ignore_margins(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), side, edge_margin)
    if edge_margin not in (None, '', 'auto'):
        log.info('stage1', '  page %s: edge margin set by hand, ignore margins %s' % (side, list(margins)))
    elif margins != edge_margins(side):
        log.info('stage1', '  page %s: stacked page edges, ignore margins %s' % (side, list(margins)))
    # Large first letters are taken out: they would be drawings, with the line they begin.  Then illustrations (geometry only),
    # then text outside them.
    found = [] if kind == 'contents' else initials.find(seen[0], margins, lang, seen[1], f)
    found = [i for i in found if not any(areas.part_in(i['bbox'], a['box']) >= .5 for a in invalid)]
    if found:
        log.info('stage1', '  large first letter: %s' % ', '.join('%s (%s, %d line%s) at %s' % (
            i['letter'], i['kind'], i['lines'], '' if i['lines'] == 1 else 's', i['bbox']) for i in found))
        rgb = initials.paint_over(rgb, found)
        if full:
            lettered = full
            full = lambda: initials.paint_over(lettered(), found, f)
    far = areas.find_spaced(rgb, margins, lang, hires=full, f=f) if spaced and kind != 'contents' else []
    if far:                                     # read alone, as if marked by hand
        log.info('stage1', '  widely spaced letters: %d line(s) at %s' % (len(far), ', '.join(str(a['box']) for a in far)))
        marked, rgb = list(marked) + far, areas.paint_over(rgb, far)
        if full:
            apart = full
            full = lambda: areas.paint_over(apart(), far, f)
    turned, plain, plain_full = vertical.find(rgb, margins, lang, hires=full, f=f) if spaced and kind != 'contents' else [], rgb, full
    while True:                                 # text that runs up or down: as well, unless it stands in a drawing
        rgb, full = plain, plain_full
        if turned:
            rgb = areas.paint_over(plain, turned)
            if full:
                full = lambda now=turned: areas.paint_over(plain_full(), now, f)
        image_regions = [dict(r, type='image_or_drawing') for r in detect_illustrations(areas.put_back(rgb, drawn, invalid), side, margins)]
        image_regions = [r for r in image_regions if not any(areas.part_in(r['bbox'], a['box']) >= areas.SAME for a in invalid)]
        keep = vertical.outside(turned, image_regions)
        if len(keep) == len(turned):
            break
        turned = keep
    if turned:
        log.info('stage1', '  text that runs up or down the page: %s' % ', '.join('%s (%s)' % (a['box'], a['turn']) for a in turned))
        marked = list(marked) + turned
    image_regions = areas.cut_pictures(image_regions, marked, rgb)
    cont = None if kind == 'text' else nonstandard.detect(rgb, side, margins, lang, full, f, kind == 'contents', groups, [r['bbox'] for r in image_regions])
    if cont and (far or turned):                            # its lines belong to the entries
        return process_page(*seen[:1], side, x_offset, lang, edge_margin, seen[1], f, every, kind, False)
    if kind == 'contents' and not cont:
        log.info('stage1', '  WARNING: set to be a table of contents, but no page numbers were found: read as text')
        return process_page(*seen[:1], side, x_offset, lang, edge_margin, seen[1], f, every, 'text')
    if cont:
        image_regions = contents.share_with_pictures(cont, image_regions)
        for s in cont.pop('stamps', []):                    # a library's stamp over the list is a picture, whatever stands in it
            if not any(areas.part_in(s, r['bbox']) >= areas.SAME for r in image_regions + [{'bbox': a['box']} for a in invalid]):
                image_regions.append({'bbox': s, 'detector': 'stamp', 'type': 'image_or_drawing'})
        cont['left'] = nonstandard.leftovers(rgb, cont, margins, [r['bbox'] for r in image_regions] + [a['box'] for a in marked])
        text_regions = []
        log.info('stage1', '  a table of contents in %s: %d entries, %d page numbers%s' % ('two columns' if cont['class'] == 'contents-2' else 'one column',
                 len(cont['entries']), len(cont['numbers']), ', %d other piece(s) of print' % len(cont['left']) if cont['left'] else ''))
    else:
        text_regions = detect_text_regions(rgb, lang, side, exclude=[mask_box(r) for r in image_regions], margins=margins)
    # Estimate body line height and classify text regions by typography scale.
    hs=[r['ocr_line_height'] for r in text_regions if r['ocr_line_height']>0]
    body_h=float(np.median(hs)) if hs else 20
    regions=[]
    for r in text_regions:
        h=r['ocr_line_height']
        if h >= body_h*1.35 and len(r['text'].splitlines()) <= 4:
            r['type']='heading'
        elif h <= body_h*.72 and len(r['text'].splitlines()) <= 5:
            r['type']='caption'
        else:
            r['type']='text'
        r['side']=side
        x1,y1,x2,y2=r['bbox']; r['bbox_global']=[x1+x_offset,y1,x2+x_offset,y2]
        regions.append(r)
    for i,r in enumerate(image_regions+areas.regions(marked),len(regions)+1):
        r['id']=i; r['side']=side
        x1,y1,x2,y2=r['bbox']; r['bbox_global']=[x1+x_offset,y1,x2+x_offset,y2]
        regions.append(r)
    regions.sort(key=lambda r:(r['bbox'][1],r['bbox'][0]))
    return regions, margins, cont, found

def draw_debug(rgb, regions, out_path):
    img=cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR).copy()
    for r in regions:
        x1,y1,x2,y2=r['bbox_global']
        color=(0,180,0) if r['type']=='text' else ((255,120,0) if r['type']=='heading_or_caption' else (180,0,220))
        cv2.rectangle(img,(x1,y1),(x2,y2),color,3)
        label=f"{r['id']} {r['type']}"
        cv2.rectangle(img,(x1,max(0,y1-28)),(min(img.shape[1]-1,x1+250),y1),color,-1)
        cv2.putText(img,label,(x1+5,max(18,y1-7)),cv2.FONT_HERSHEY_SIMPLEX,.55,(255,255,255),1,cv2.LINE_AA)
    cv2.imwrite(str(out_path),img)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('input', type=Path)
    ap.add_argument('-o','--output', type=Path, default=Path('output'))
    ap.add_argument('--lang', default='deu')
    ap.add_argument('--scale', default='auto',
                    help='full px per working px for layout analysis. auto (default) measures the body line pitch and compares it with the sample scans (~23 px); a number forces it (1 = analyse the scan as is). Larger scans are analysed on a downscaled copy; OCR and figures use the full-resolution pixels')
    ap.add_argument('--edge-margin', default='auto',
                    help='px of the working page to ignore at the outer side (book edge): auto = detect the stacked page '
                         'edges (at least 65 px), or a number set by hand (0 = nothing)')
    ap.add_argument('--layout', choices=['spread','page','crop'], default='spread',
                    help='spread: open book, split at the gutter (default); page: one whole page; crop: part of a page')
    ap.add_argument('--picture', choices=scan_settings.PICTURES,
                    help='keep the page (all, or the left / right one of a spread) as a picture: nothing on it is read')
    ap.add_argument('--straighten', default='', metavar='SIDE=DEGREES',
                    help='tilt set by hand instead of measured, e.g. R=1.3 or L=0,R=-0.5 (P: a scan that is one page); '
                         'positive: the text lines run down to the right')
    ap.add_argument('--page-type', default='', metavar='SIDE=TYPE',
                    help='what a page is instead of deciding it: text or contents, e.g. L=contents (P: a scan that is one page)')
    ap.add_argument('--areas', default='[]', metavar='JSON',
                    help='areas of the scan marked by hand as text or picture, see areas.py')
    args=ap.parse_args()
    try:
        marked=scan_settings.check_areas(json.loads(args.areas))
    except ValueError as e:                  # ScanSettingsError is one
        ap.error('--areas: %s' % e)
    try:
        tilt=scan_settings.parse_straighten(args.straighten)
    except scan_settings.ScanSettingsError as e:
        ap.error('--straighten: %s' % e)
    try:
        types=scan_settings.parse_page_type(args.page_type)
    except scan_settings.ScanSettingsError as e:
        ap.error('--page-type: %s' % e)
    typeface.use(args.lang)
    args.output.mkdir(parents=True,exist_ok=True)
    log.info('stage1','loading %s' % args.input)
    full=load_rgb(args.input)
    log.info('stage1','image %dx%d px, layout=%s' % (full.shape[1],full.shape[0],args.layout))
    f,scale_info=estimate_scale(full,None if args.scale=='auto' else float(args.scale),dpi=scan_dpi(args.input))
    # Layout analysis is tuned in pixels for the sample scans (body line pitch ~23 px). A larger scan is
    # analysed on an area-averaged working copy; full-resolution pixels are kept
    # for OCR and for the extracted figures (same split and the same affine map).
    if f>1:
        log.info('stage1','scale %.2f (%s): analysing a %dx%d working copy, OCR/figures use full resolution' % (f,('body line pitch %s px' % scale_info['line_pitch_px']) if 'line_pitch_px' in scale_info else scale_info.get('note','forced'),round(full.shape[1]/f),round(full.shape[0]/f)))
    else:
        log.info('stage1','scale 1.0 (%s): analysing the scan as it is' % (('line pitch %s px' % scale_info['line_pitch_px']) if 'line_pitch_px' in scale_info else scale_info.get('note','forced')))
    rgb=cv2.resize(full,(int(round(full.shape[1]/f)),int(round(full.shape[0]/f))),interpolation=cv2.INTER_AREA) if f>1 else full
    spread={'file':str(args.input),'width':rgb.shape[1],'height':rgb.shape[0],'scale':f,'scale_info':scale_info,
            'full_width':full.shape[1],'full_height':full.shape[0],'pages':[]}
    deskewed=[]
    for side,page,offset in split_page(rgb,args.layout):
        page_no=len(spread['pages'])+1
        # Skew differs per page (0.4-1.0 deg in the samples), so each page is
        # straightened on its own before any analysis. All coordinates below
        # refer to the deskewed page image saved next to the JSON.
        log.info('stage1','page %d (%s, x=%d, %dx%d): deskew...' % (page_no,side,offset,page.shape[1],page.shape[0]))
        picture=scan_settings.picture_of({'picture':args.picture},side)
        # a page kept as a picture is shown as it was scanned, unless a human straightened it
        page,skew=deskew_page(page,tilt.get('P' if side=='C' else side,0.0 if picture else None),refine=not picture)
        if skew.get('set_by_hand_deg'): log.info('stage1','  set by hand: %.2f deg, fine adjustment %+.2f deg' % (skew['set_by_hand_deg'],skew['angle_deg']-skew['set_by_hand_deg']))
        log.info('stage1','  skew: baselines %.2f deg, column edges %.2f deg (%s, %d lines)' % (skew['angle_deg'],skew['edge_tilt_deg'],skew['edge_model'],skew['lines_used']))
        def full_page(made=[],shape=page.shape,offset=offset,skew=skew):
            if not made:
                fp=full[:,int(round(offset*f)):int(round((offset+shape[1])*f))]
                m=correction_matrix(skew['baseline_slope'],skew['edge_slope'],fp.shape)
                made.append(apply_correction(fp,m) if (abs(skew['baseline_slope'])>=.0005 or abs(skew['edge_slope'])>=.0005) else fp)
            return made[0]
        if picture:
            log.info('stage1','  kept as a picture: nothing is read')
            h,w=page.shape[:2]
            regions,margins,cont=[{'bbox':[0,0,w,h],'detector':'whole_page','type':'image_or_drawing','id':1,'side':side,
                                   'bbox_global':[offset,0,offset+w,h]}],(0,0,0,0),None
            found=[]
        else:
            log.info('stage1','  detecting illustrations and text regions...')
            here=areas.on_page(marked,(rgb.shape[1],rgb.shape[0]),offset,(page.shape[1],page.shape[0]),skew['matrix_src_to_dst'])
            here_valid,invalid=areas.split(here)
            if here_valid: log.info('stage1','  %d area(s) marked by hand' % len(here_valid))
            if invalid: log.info('stage1','  %d invalid area(s), not part of the book: %s' % (len(invalid),', '.join(str(a['box']) for a in invalid)))
            regions,margins,cont,found=process_page(page,side,offset,args.lang,args.edge_margin,full_page if f>1 else None,f,here,types.get('P' if side=='C' else side,''))
            if invalid:                         # gone from the saved page, so that no later stage finds it
                stay=[r['bbox'] for r in regions if 'image' in r['type'] or 'drawing' in r['type']]+[a['box'] for a in here_valid]
                page=areas.erase(page,invalid,stay)
                full_page=lambda old=full_page: areas.erase(old(),invalid,stay,f)
        nimg=sum('image' in r['type'] or 'drawing' in r['type'] for r in regions)
        log.info('stage1','  found %d illustrations, %d text regions' % (nimg,len(regions)-nimg))
        for r in regions: log.debug('stage1','%s %s %s' % (r['id'],r['type'],[int(v) for v in r['bbox']]))
        name=f"page_{page_no:02d}_{side}.png"
        Image.fromarray(page).save(args.output/name)
        deskewed.append(page)
        rec={'page':page_no,'side':side,'x_offset':offset,'width':page.shape[1],'height':page.shape[0],
             'skew_deg':skew['angle_deg'],'deskew':skew,'page_image':name,'scale':f,
             'ignore_margins':[int(v) for v in margins],'regions':regions}
        if found: rec['initials']=found
        if not picture and invalid: rec['invalid']=[a['box'] for a in invalid]
        if cont: rec.update({'page_type':'contents','contents':cont})
        if picture: rec['page_type']='picture'
        if f>1:
            fp=full_page()
            fname=f"page_{page_no:02d}_{side}_full.png"
            log.info('stage1','  writing full-resolution page %s (%dx%d)' % (fname,fp.shape[1],fp.shape[0]))
            Image.fromarray(fp).save(args.output/fname,compress_level=1)
            rec.update({'page_image_full':fname,'full_width':fp.shape[1],'full_height':fp.shape[0]})
        spread['pages'].append(rec)
    all_regions=[r for p in spread['pages'] for r in p['regions']]
    if log.debug_images():        # overlay on the deskewed spread (same geometry as the original)
        draw_debug(np.hstack(deskewed),all_regions,args.output/'debug_layout.png')
    with open(args.output/'page_structure.json','w',encoding='utf-8') as f:
        json.dump(spread,f,ensure_ascii=False,indent=2,default=lambda o: o.item() if hasattr(o, 'item') else str(o))
    print(json.dumps({'input':str(args.input),'pages':len(spread['pages']),'regions':len(all_regions),'output':str(args.output/'page_structure.json')},indent=2))

if __name__=='__main__': main()
