"""Human-reviewed test regions, frozen before running new OCR."""
from pathlib import Path
import hashlib
import json
from PIL import Image, ImageDraw, ImageOps

OUT = Path(__file__).resolve().parent
SRC = Path(r'C:\Users\saher\Downloads\circuit textbook diagram')

def target(text, x, y, w=.10, h=.025):
    return dict(text=text, box=[max(0,x-w/2),max(0,y-h/2),min(1,x+w/2),min(1,y+h/2)])

def photo(n, crop, labels):
    return dict(file=next(SRC.glob(f'photo_{n}_*.jpg')).name, group='supplied', crop=crop, targets=labels)

def screen(stamp, labels, group='extra'):
    return dict(file=f'Screenshot 2026-11-{stamp}.png', group=group, crop=[0,0,1,1], targets=labels)

cases = [
screen('27 014317 - Copy', [target('4Ω',.28,.08,.11,.09), target('1Ω',.58,.08,.12,.09), target('5Ω',.54,.33,.11,.10), target('12V',.25,.45,.14,.10), target('8V',.83,.45,.13,.10), target('3Ω',.29,.73,.12,.10), target('2Ω',.59,.73,.12,.10), target('6Ω',.045,.45,.09,.10)], 'supplied'),
screen('27 014121', [target('4Ω',.46,.10,.13,.16), target('3Ω',.73,.10,.13,.16), target('2Ω',.16,.58,.20,.20), target('9Ω',.92,.58,.16,.20), target('24V',.65,.58,.20,.20)], 'supplied'),
photo(100,[.14,.355,.88,.75], [target('5Ω',.45,.378,.12,.025),target('15Ω',.445,.487,.14,.027),target('10Ω',.445,.552,.14,.027),target('5Ω',.447,.612,.14,.027),target('10Ω',.64,.5,.13,.028)]),
photo(99,[.07,.485,.81,.84], [target('40Ω',.355,.505,.14,.028),target('4Ω',.555,.504,.14,.028),target('16Ω',.32,.666,.14,.028),target('15Ω',.57,.642,.14,.028),target('10Ω',.57,.743,.14,.028),target('1Ω',.396,.778,.12,.028),target('9V',.40,.811,.12,.028)]),
photo(98,[.19,.312,.69,.529], [target('10A',.301,.333,.085,.024),target('5Ω',.40,.328,.075,.024),target('3Ω',.54,.333,.075,.024),target('6Ω',.407,.399,.065,.026),target('6Ω',.652,.425,.070,.026),target('5Ω',.36,.509,.070,.026),target('9Ω',.535,.512,.070,.026)]),
photo(97,[.25,.322,.60,.55], [target('8Ω',.343,.366,.09,.040),target('16Ω',.506,.372,.09,.040),target('24Ω',.34,.453,.09,.040),target('32Ω',.505,.456,.09,.040),target('0.5Ω',.476,.489,.14,.026),target('12V',.455,.534,.14,.026)]),
photo(96,[.21,.43,.77,.715], [target('10Ω',.339,.467,.09,.026),target('20Ω',.516,.467,.09,.026),target('30Ω',.672,.447,.09,.026),target('30Ω',.667,.541,.09,.026),target('15V',.485,.7,.14,.027)]),
photo(95,[.34,.322,.86,.54], [target('10Ω',.515,.338,.15,.027),target('20Ω',.516,.386,.15,.027),target('30Ω',.712,.361,.15,.027),target('2V',.446,.439,.14,.032),target('3V',.565,.439,.14,.032),target('2V',.448,.517,.14,.027),target('3V',.607,.516,.14,.027)]),
photo(94,[.24,.341,.58,.589], [target('5Ω',.421,.386,.07,.026),target('17Ω',.285,.466,.075,.026),target('3Ω',.555,.456,.07,.026),target('4Ω',.427,.497,.07,.026),target('9Ω',.418,.575,.07,.026)]),
photo(80,[.073,.25,.805,.546], [target('10Ω',.32,.273,.095,.028),target('5Ω',.555,.287,.095,.028),target('8Ω',.32,.447,.095,.028),target('12Ω',.558,.455,.095,.028),target('40V',.36,.529,.16,.030)]),
photo(73,[.18,.47,.74,.687], [target('10Ω',.258,.578,.09,.025),target('10Ω',.373,.578,.09,.025),target('10Ω',.512,.523,.09,.025),target('20Ω',.634,.523,.09,.025),target('20Ω',.557,.626,.09,.025),target('3V',.365,.65,.09,.025)]),
photo(57,[.10,.269,.85,.55], [target('10Ω',.41,.287,.16,.027),target('10Ω',.42,.335,.16,.027),target('10Ω',.42,.377,.16,.027),target('10Ω',.60,.37,.09,.027),target('15V',.405,.515,.19,.029)]),
photo(49,[.21,.47,.66,.64], [target('8Ω',.42,.49,.08,.023),target('6Ω',.384,.521,.08,.023),target('10Ω',.432,.559,.08,.023),target('2Ω',.563,.514,.08,.023),target('1.2Ω',.36,.578,.09,.023),target('12V',.32,.624,.10,.023)]),
photo(32,[.42,.505,.81,.743], [target('8Ω',.528,.54,.10,.027),target('24Ω',.678,.553,.10,.027),target('32Ω',.511,.624,.10,.027),target('40Ω',.637,.608,.10,.027),target('12V',.539,.721,.10,.027)]),
photo(30,[.019,.33,.453,.514], [target('3Ω',.185,.36,.12,.025),target('6Ω',.168,.42,.12,.025),target('10Ω',.406,.443,.10,.025),target('6V',.17,.501,.10,.025)]),
screen('26 235139', [target('1Ω',.39,.055,.12,.11),target('2Ω',.427,.375,.12,.14),target('1Ω',.39,.57,.12,.12),target('2Ω',.628,.214,.14,.14),target('10V',.41,.94,.15,.12)]),
screen('27 012413', [target('270Ω',.294,.32,.16,.12),target('1kΩ',.15,.41,.13,.13),target('2kΩ',.15,.64,.13,.13),target('3kΩ',.40,.64,.14,.13),target('1kΩ',.48,.89,.14,.13),target('26V',.77,.47,.15,.13)]),
screen('27 012743', [target('4Ω',.24,.17,.13,.12),target('12Ω',.64,.17,.17,.12),target('6Ω',.26,.54,.14,.12),target('20Ω',.68,.54,.18,.12),target('2Ω',.45,.37,.12,.12),target('12V',.46,.71,.19,.12)]),
screen('27 012833', [target('120Ω',.37,.13,.26,.10),target('180Ω',.37,.46,.26,.10),target('200Ω',.70,.29,.26,.12),target('12V',.40,.91,.15,.12)]),
screen('27 013734', [target('10Ω',.30,.18,.15,.13),target('20Ω',.72,.16,.15,.13),target('25Ω',.31,.61,.15,.13),target('100Ω',.59,.44,.23,.13)]),
]

for index,c in enumerate(cases,1):
    c['id']=f'{index:02d}'
    p=SRC/c['file'];c['source']=str(p);c['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    im=Image.open(p).convert('RGB');w,h=im.size;c['source_size']=[w,h]
    b=[round(v*(w if i%2==0 else h)) for i,v in enumerate(c['crop'])]
    c['crop_pixels']=b
    crop=im.crop(tuple(b));cw,ch=crop.size
    ratio=min(1,1800/max(cw,ch));nw,nh=round(cw*ratio),round(ch*ratio)
    crop=crop.resize((nw,nh),Image.Resampling.LANCZOS) if ratio<1 else crop
    c['input_size']=[nw,nh]
    for j,t in enumerate(c['targets'],1):
        tb=[round(v*(w if i%2==0 else h)) for i,v in enumerate(t.pop('box'))]
        t['bbox']=[round((tb[i]-b[i%2])*ratio,2) for i in range(4)]
        t['id']=f'{index:02d}.{j}'
    c['input_file']=f'inputs/{index:02d}.png';dest=OUT/c['input_file'];dest.parent.mkdir(exist_ok=True);crop.save(dest)
    annotated=crop.copy();d=ImageDraw.Draw(annotated)
    for t in c['targets']:
        d.rectangle(t['bbox'],outline='red',width=2);d.text((t['bbox'][0],max(0,t['bbox'][1]-13)),t['id'],fill='blue')
    annotated.thumbnail((720,430));review=Image.new('RGB',(740,470),'#eeeeee');review.paste(annotated,(10,30));ImageDraw.Draw(review).text((10,8),f"{c['id']} {c['file']}",fill='black');review.save(OUT/f"review-{index:02d}.jpg")

(OUT/'gold.json').write_text(json.dumps({'scope':'Primary figure numeric values and units only. Human visual transcription; no OCR-derived gold.','cases':cases},ensure_ascii=False,indent=2),encoding='utf-8')
for start in range(0,len(cases),5):
    sheet=Image.new('RGB',(1480,1410),'white')
    for i,c in enumerate(cases[start:start+5]):
        sheet.paste(Image.open(OUT/f"review-{c['id']}.jpg"),((i%2)*740,(i//2)*470))
    sheet.save(OUT/f'review-sheet-{start//5+1}.jpg')
print(f'{len(cases)} images, {sum(len(c["targets"]) for c in cases)} labels')
