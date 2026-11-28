"""Build a compact, evidence-based PDF report from the captured pipeline trace."""
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage, PageBreak, Flowable, KeepTogether
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'output' / 'pdf'
OUT.mkdir(parents=True, exist_ok=True)
D = json.loads((HERE / 'analysis.json').read_text(encoding='utf-8'))
M = json.loads((HERE / 'trace_meta.json').read_text(encoding='utf-8'))
R = json.loads((HERE / 'render_results.json').read_text(encoding='utf-8'))
S = D['scene']
FONT = Path('C:/Windows/Fonts')
for name, file in [('Arial','arial.ttf'),('Arial-Bold','arialbd.ttf'),('Arial-Italic','ariali.ttf'),('CourierNew','cour.ttf')]:
    pdfmetrics.registerFont(TTFont(name, str(FONT / file)))
pdfmetrics.registerFontFamily('Arial',normal='Arial',bold='Arial-Bold',italic='Arial-Italic',boldItalic='Arial-Bold')
BLACK = colors.HexColor('#000000')
NAVY = colors.HexColor('#263e58')
GRAY = colors.HexColor('#58616c')
PALE = colors.HexColor('#f2f5f8')
LINE = colors.HexColor('#d9d9d9')
W,H = A4
CW = W-96
styles = {
 'title': ParagraphStyle('Title',fontName='Arial-Bold',fontSize=23,leading=28,textColor=BLACK,spaceAfter=10),
 'h1': ParagraphStyle('Heading1',fontName='Arial-Bold',fontSize=17,leading=21,textColor=BLACK,spaceAfter=12),
 'h2': ParagraphStyle('Heading2',fontName='Arial-Bold',fontSize=12,leading=16,textColor=BLACK,spaceBefore=8,spaceAfter=6),
 'body': ParagraphStyle('Body',fontName='Arial',fontSize=10.5,leading=15.2,textColor=BLACK,spaceAfter=8),
 'small': ParagraphStyle('Small',fontName='Arial',fontSize=9,leading=12.3,textColor=BLACK,spaceAfter=6),
 'caption': ParagraphStyle('Caption',fontName='Arial-Italic',fontSize=8.7,leading=11.5,textColor=GRAY,spaceBefore=5,spaceAfter=11),
 'cell': ParagraphStyle('Cell',fontName='Arial',fontSize=9,leading=12,textColor=BLACK),
 'th': ParagraphStyle('TableHead',fontName='Arial-Bold',fontSize=9,leading=12,textColor=colors.white),
 'eq': ParagraphStyle('Equation',fontName='Arial',fontSize=12,leading=18,textColor=BLACK,spaceAfter=4),
 'code': ParagraphStyle('Code',fontName='CourierNew',fontSize=8.3,leading=11,textColor=BLACK,spaceAfter=0),
}
story=[]
def p(text,style='body'):
    story.append(Paragraph(text,styles[style]))
def h(text):p(text,'h2')
def gap(n=5):story.append(Spacer(1,n))
def page(title):
    story.append(PageBreak());p(title,'h1')
def pic(file,width=CW,maxheight=None,caption=None):
    img=Image.open(HERE/file)
    ww=width;hh=ww*img.height/img.width
    if maxheight and hh>maxheight:ww*=maxheight/hh;hh=maxheight
    im=RLImage(str(HERE/file),width=ww,height=hh);im.hAlign='CENTER';story.append(im)
    if caption:p(caption,'caption')
def table(headers,rows,widths=None,fs=None):
    data=[[Paragraph(escape(str(x)),styles['th']) for x in headers]]
    for row in rows:
        data.append([Paragraph(str(x),styles['cell']) for x in row])
    t=Table(data,colWidths=widths or [CW/len(headers)]*len(headers),hAlign='LEFT',repeatRows=1)
    cmds=[('BACKGROUND',(0,0),(-1,0),NAVY),('GRID',(0,0),(-1,-1),.5,LINE),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]
    for row in range(1,len(data)):
        if row%2==0:cmds.append(('BACKGROUND',(0,row),(-1,row),PALE))
    t.setStyle(TableStyle(cmds));story.append(t);gap(7)

def label(draw,xy,text,color,fontsize=21):
    font=ImageFont.truetype(str(FONT/'arialbd.ttf'),fontsize)
    x,y=xy
    bb=draw.textbbox((x,y),text,font=font)
    draw.rectangle((bb[0]-5,bb[1]-3,bb[2]+5,bb[3]+3),fill='white')
    draw.text((x,y),text,font=font,fill=color,stroke_width=0)

# Diagnostic figures use actual output boxes, masks and polylines.
full=Image.open(HERE/'01_decoded.png').convert('RGB')
dr=ImageDraw.Draw(full)
dr.rectangle(M['figure']['bbox'],outline='#0b6f80',width=7)
label(dr,(280,365),'Automatically selected figure f3','#0b6f80',29)
full.save(HERE/'region.png')
crop=Image.open(HERE/'02_figure.png').convert('RGB')
im=crop.copy();dr=ImageDraw.Draw(im)
colors_by={'block':'#b04a20','incline':'#146f8a','floor':'#2958a5','angle_mark':'#7651a8','ground_hatch':'#385e39','text_label':'#686868'}
for row in D['diagnostics']['detections']:
    if row['type']=='text_label':continue
    x0,y0,x1,y1=row['bbox'];co=colors_by[row['type']]
    dr.rectangle((x0,y0,x1,y1),outline=co,width=4)
    text=f"{row['type']}  {row['confidence']:.3f}"
    xx=x0+5;yy=y0+5
    if row['type']=='incline':xx=110;yy=248
    if row['type']=='ground_hatch':xx=400;yy=435
    if row['type']=='floor':xx=62;yy=385
    if row['type']=='angle_mark':xx=635;yy=300
    label(dr,(xx,yy),text,co,19)
im.save(HERE/'detections.png')
im=crop.copy();dr=ImageDraw.Draw(im)
for i,row in enumerate(D['diagnostics']['texts']):
    dr.rectangle(row['bbox'],outline='#0b6f80',width=4)
    x,y,_,_=row['bbox']
    yy=40 if i==0 else (20 if i==1 else 290)
    text=f"OCR{i+1}  {row['text']}  ({row['confidence']:.3f})"
    label(dr,(max(10,x),yy),text,'#0b6f80',21)
im.save(HERE/'ocr.png')
im=crop.copy();dr=ImageDraw.Draw(im)
for sf in S['surfaces']:
    co='#146f8a' if sf['type']=='incline' else '#2958a5'
    pts=[tuple(x) for x in sf['polyline']]
    dr.line(pts,fill=co,width=5)
    for x,y in pts:dr.ellipse((x-6,y-6,x+6,y+6),fill=co)
dr.line([tuple(x) for x in S['bodies'][0]['mask']]+[tuple(S['bodies'][0]['mask'][0])],fill='#c05b21',width=5)
label(dr,(270,22),'B1  measured body polygon','#c05b21',22)
label(dr,(90,260),'S2  fitted incline line','#146f8a',22)
label(dr,(92,440),'S1  fitted ground line','#2958a5',20)
im.save(HERE/'geometry.png')

class Pipeline(Flowable):
    def __init__(self):super().__init__();self.width=CW;self.height=122
    def draw(self):
        c=self.canv; bw=(CW-32)/5;bh=43
        names=[('1','Decode image'),('2','Find and route'),('3','Detect parts'),('4','Read text'),('5','Fit geometry'),('6','Bind values'),('7','Compile scene'),('8','Solve physics'),('9','Rebuild image'),('10','Interact')]
        for i,(n,title) in enumerate(names):
            row=0 if i<5 else 1;col=i%5
            x=col*(bw+8);y=75-row*65
            c.setFillColor(PALE);c.setStrokeColor(LINE);c.roundRect(x,y,bw,bh,4,fill=1,stroke=1)
            c.setFillColor(BLACK);c.setFont('Arial-Bold',9);c.drawString(x+9,y+27,n)
            c.setFont('Arial',8.4);c.drawString(x+9,y+11,title)
            if col<4:
                c.setStrokeColor(GRAY);c.line(x+bw,y+21,x+bw+7,y+21)
        c.setStrokeColor(GRAY);c.line(CW-8,75,CW-8,68);c.line(CW-8,68,8,68);c.line(8,68,8,53)
        c.setFillColor(GRAY);c.setFont('Arial',8);c.drawString(0,0,'Each stage retains the source image and adds evidence or executable state.')

class Plot(Flowable):
    def __init__(self):super().__init__();self.width=CW;self.height=142
    def draw(self):
        c=self.canv
        for idx,(name,unit,key,color) in enumerate([('Downslope displacement','m','q','#0b6f80'),('Speed','m/s','v','#b04a20')]):
            x0=39+idx*(CW/2);y0=25;ww=CW/2-56;hh=85
            c.setStrokeColor(LINE)
            for f in (0,.5,1):c.line(x0,y0+hh*f,x0+ww,y0+hh*f)
            vals=[(R['states'][0]['scalars']['q']-st['scalars']['q']) if key=='q' else abs(st['scalars']['v']) for st in R['states']]
            vmax=max(vals)*1.08
            c.setStrokeColor(BLACK);c.line(x0,y0,x0+ww,y0);c.line(x0,y0,x0,y0+hh)
            c.setFillColor(BLACK);c.setFont('Arial-Bold',9);c.drawString(x0,123,name)
            c.setFont('Arial',8)
            for frac in (0,.5,1):
                c.drawRightString(x0-6,y0+hh*frac-3,f'{vmax*frac:.1f}')
                c.drawCentredString(x0+ww*frac,y0-12,f'{R["duration"]*frac:.2f}')
            c.drawString(x0-27,y0+hh+5,unit);c.drawString(x0+ww-4,4,'s')
            path=c.beginPath()
            for j,(st,v) in enumerate(zip(R['states'],vals)):
                xx=x0+ww*st['t']/R['duration'];yy=y0+hh*v/vmax
                if j==0:path.moveTo(xx,yy)
                else:path.lineTo(xx,yy)
            c.setStrokeColor(colors.HexColor(color));c.setLineWidth(1.7);c.drawPath(path)

# Page 1
p('From textbook diagram to interactive physics simulation','title')
p('An end to end pipeline report for a 5 kg block on a 30 degree inclined plane','body')
p('<b>Case study</b>  Supplied image 1 (41).png &nbsp;&nbsp; <b>Project</b>  Living Physics<br/><b>Report date</b>  26 November 2026 &nbsp;&nbsp; <b>Source snapshot</b>  6edd4d0','small')
h('Purpose and result')
p('This report traces the supplied textbook photograph through the existing image analysis, scene construction, physics and augmentation pipeline. Each stage identifies its input, processing component and concrete output. The figures and numerical results come from a local run on this image, rather than an illustrative recognition example.')
p('<b>Result.</b> The pipeline identifies one block on an incline, reads a mass of 5 kg and an angle of 30°, and produces a working augmented animation. The default solver gives <b>4.905 m/s² downhill</b>. With the textbook convention g = 9.8 m/s², the result is <b>4.9 m/s²</b>. The scene remains marked <b>partial</b> and <b>needs review</b> because physical scale and initial conditions are assumed.')
pic('01_decoded.png',width=373,maxheight=249,caption='Figure 1. Original supplied photograph. The question describes a smooth plane; the adjacent worked solution is outside the selected diagram region.')
h('Pipeline followed in this case')
story.append(Pipeline())

# Page 2
page('Stages 1 and 2  Image intake and figure selection')
h('Stage 1  Decode and preserve the image')
p('<b>Input:</b> the original PNG file. <b>Component:</b> shared image decoding in <i>backend/core/preprocess.py</i>. <b>Output:</b> a 1536 × 1024 pixel colour raster. The decoder checks file size and dimensions, applies EXIF orientation where present and limits large images to a maximum side of 1800 pixels. This image requires no resizing.')
p('Mechanics retains the decoded pixels. It does not apply the circuit preprocessing perspective warp or ruling removal, because later geometry and overlays must stay in the same coordinate system. Photograph distortion therefore remains visible and must be handled when interpreting printed angles.')
h('Stage 2  Locate the figure and route its physics domain')
p('<b>Input:</b> the decoded page raster. <b>Component:</b> page layout and domain routing in <i>backend/page/figures.py</i>. Connected ink and long strokes propose figure regions; the circuit, optics and mechanics detectors score each crop. <b>Output:</b> region f3, classified as mechanics, containing a block and an incline.')
pic('region.png',width=347,maxheight=232,caption='Figure 2. Actual automatic region on the page. The teal outline is a report annotation of the returned bounding box, not an additional processing step.')
table(['Returned field','Output for this image'],[
 ('Page bounding box','[271, 410, 1194, 889] pixels'),
 ('Figure raster','923 × 479 pixels'),
 ('Domain scores','Mechanics 2.645; circuit 0.000; optics 0.000'),
 ('Coordinate mapping','x<sub>page</sub> = x<sub>crop</sub> + 271; y<sub>page</sub> = y<sub>crop</sub> + 410'),
], [138,CW-138])
p('The crop excludes the adjacent answer, preventing answer text from becoming an input parameter. It also excludes most of the Bengali question. The smooth-surface condition is confirmed by manual reading of the full source; this run does not establish automatic understanding of that sentence.','small')

# Page 3
page('Stages 3 and 4  Object detection and text reading')
h('Stage 3  Detect the physical and annotation objects')
p('<b>Input:</b> the 923 × 479 crop. <b>Component:</b> the independent mechanics YOLO detector, using <i>models/mechanics.pt</i> with a 960 pixel inference setting and a 21-class schema. <b>Output:</b> eight detections: one block, incline, floor, ground hatch and angle mark, plus three text regions. Boxes locate candidates; they do not yet define exact geometry.')
pic('detections.png',width=CW,maxheight=208,caption='Figure 3. Returned detection boxes over the input crop. Key detector scores are block 0.916, incline 0.898, angle mark 0.848 and floor 0.635. Scores are not calibrated probabilities of correctness.')
h('Stage 4  Read labels with local OCR')
p('<b>Input:</b> the same crop and detected text regions. <b>Component:</b> the RapidOCR page reader in <i>fast_ocr.py</i>, followed by mechanics text fusion and token parsing. The hybrid reader is a fallback, but the page reader succeeds here. <b>Output:</b> raw strings, native text boxes, engine identity and confidence scores.')
pic('ocr.png',width=CW,maxheight=200,caption='Figure 4. Actual OCR output. The extraneous question mark is retained as raw evidence but does not become a physical parameter.')
p('<b>Parsed output:</b> mass = 5 kg and angle = 30 deg. The question mark supplies no numeric parameter.','small')

# Page 4
page('Stages 5 and 6  Geometry and parameter association')
h('Stage 5  Recover outlines and physical relationships')
p('<b>Input:</b> the crop pixels and object boxes. <b>Component:</b> mechanics measurement, outline fitting and relationship construction. <b>Output:</b> a polygon for body B1, a ground line S1, an incline line S2 and the relationship <b>B1 SUPPORTED_BY S2</b>. The measured body-to-surface distance is 0.502 pixels, supporting contact.')
pic('geometry.png',width=CW,maxheight=224,caption='Figure 5. Actual measured polygon and fitted lines, annotated for this report. All coordinates are relative to the selected crop.')
table(['Measurement','Actual output','Interpretation'],[
 ('Incline line','791.25 px; |angle| = 25.45°','Image-space line fit'),
 ('Fit residual','1.11 px','Small perpendicular fit error'),
 ('Ground line','750.35 px; angle = 1.82°','Photographed baseline is tilted'),
 ('Contact relation','B1 → S2; supported','Body rests on the incline'),
],[116,163,CW-279])
p('The photographed line angle is not the authoritative physical angle. Perspective and drawing geometry can differ from the printed value. Here the accepted OCR label sets the solver angle to 30°. The system keeps the image line for registration and the printed angle for physics.','small')
h('Stage 6  Attach each quantity to its owner')
p('<b>Input:</b> parsed OCR quantities, geometry and candidate objects. <b>Component:</b> typed, distance-limited association. <b>Output:</b> two accepted assignments: <b>m=5 kg → bodies.B1.mass</b> and <b>30° → surfaces.S2.angle_deg</b>. Their association scores are 0.904 and 0.732 respectively, distinct from raw OCR scores.')
p('The mass label lies inside the body and is included in its moving sprite. The angle label remains attached to the incline. This separates a value that moves with an object from a static geometric annotation.','small')

# Page 5
page('Stage 7  Compile and validate the simulation scene')
p('<b>Input:</b> measured objects, contact relationships and assigned quantities. <b>Components:</b> archetype selection, calibration, parameter binding and schema/readiness validation. <b>Output:</b> a portable mechanics scene with <b>archetype = incline_block</b>, body B1 on surface S2 and nine editable bindings. No missing-part completion is needed for this case.')
h('Compact view of the returned scene')
code = [
 '{ "domain": "mechanics", "archetype": "incline_block",',
 '  "body": { "id": "B1", "on_surface": "S2",',
 '            "mass": { "number": 5, "unit": "kg",',
 '                      "status": "given", "source": "ocr" } },',
 '  "incline": { "id": "S2", "angle_deg": 30 },',
 '  "direction": -1, "provenance": "partial" }',
]
codebox=Table([[Paragraph('<br/>'.join(escape(x).replace(' ','&nbsp;') for x in code),styles['code'])]],colWidths=[CW])
codebox.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),PALE),('BOX',(0,0),(-1,-1),.5,LINE),('LEFTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),10),('BOTTOMPADDING',(0,0),(-1,-1),10)]))
story.append(codebox)
p('Abbreviated for readability; the saved scene also contains masks, polylines, annotations, repairs, constraints and full Value metadata.','caption')
h('Observed values and assumptions')
table(['Quantity','Value in this run','Evidence or status'],[
 ('Mass','5 kg','Given; OCR'),('Incline angle','30°','Given; OCR'),
 ('Orientation','Rises left; slides right','Measured; direction = -1'),
 ('Gravity','9.81 m/s²','Assumed default'),
 ('Static and kinetic friction','Both 0','Assumed by engine; smooth in full question'),
 ('Ramp length','3.00 m','Assumed; no printed length'),
 ('Pixel scale','271.08 px/m','Assumed calibration'),
 ('Start position','1.976 m uphill from foot','Depends on assumed scale'),
 ('Initial speed and applied force','0 m/s; 0 N','Assumed initial state and force'),
],[138,139,CW-277])
p('<b>Validation outcome:</b> structurally valid = true; physics supported = true; readiness = needs_review. Warnings include assumed_regime and regime_slide. A valid scene can still contain uncertain physical inputs. Scale affects travel distance and stopping time; it does not change the ideal acceleration g sin θ.','body')
p('The negative direction flag tells the browser to mirror the standard solver frame back to the left-rising source image. It is an orientation convention, not negative mass or a negative physical incline angle.','small')

# Page 6
page('Stage 8  Solve the incline motion')
p('<b>Input:</b> the validated scene and current parameter overrides. <b>Component:</b> the existing TypeScript incline-block solver and mirrored coordinate wrapper. <b>Output:</b> sampled positions, velocities, energies, force vectors, summary metrics and endpoint events. For this model the engine evaluates constant-acceleration motion between events.')
h('Physics for the smooth plane')
p('Taking downhill as positive for this explanation, the normal force balances the perpendicular weight component. With no friction or applied force, only the parallel weight component drives motion.')
for eq in [
 'N = mg cos θ = 5 × 9.81 × cos 30° = <b>42.479 N</b>',
 'F<sub>parallel</sub> = mg sin θ = 5 × 9.81 × sin 30° = <b>24.525 N</b>',
 'a = F<sub>parallel</sub> / m = g sin θ = <b>4.905 m/s²</b>',
 'v(t) = v<sub>0</sub> + at; &nbsp; s(t) = v<sub>0</sub>t + ½at<super>2</super>',
]:p(eq,'eq')
gap(5)
table(['Time','Downhill displacement','Speed'],[
 ('0.00 s','0.000 m','0.000 m/s'),
 ('0.40 s','0.392 m','1.962 m/s'),
 ('0.70 s','1.202 m','3.434 m/s'),
],[85,215,CW-300])
story.append(Plot())
p('Figure 6. Motion sampled from the actual browser solver. Distances and times depend on the assumed scale, starting point and release from rest.','caption')
p('<b>Returned run:</b> 197 sampled states over 0.8142 s, ending at a bottom_contact event. The model stops when the finite-sized body reaches the drawn incline endpoint; it does not simulate a subsequent impact or motion along the horizontal floor. The solver’s internal coordinate q is positive uphill and decreases as the block descends.','small')
h('Agreement with the textbook answer')
p('Changing only gravity to 9.8 m/s² gives F<sub>parallel</sub> = 24.5 N and <b>a = 4.9 m/s²</b>, matching the visible worked solution. The small default difference is entirely due to the gravity convention, not a recognition mismatch.','body')

# Page 7
page('Stage 9  Reconstruct and augment the source drawing')
p('<b>Input:</b> the crop, body polygon, owned text, static geometry and solved states. <b>Components:</b> <i>MechanicsRenderer</i>, local background reconstruction and frame-zero checks. <b>Output:</b> the original block artwork moving over the original incline, with velocity, trail and force overlays. This mechanics route uses the measured polygon; SAM 2 is not required for this case.')
p('The renderer lifts the block and its mass label into a sprite, estimates the vacated background from nearby pixels, restores supported static strokes and places the sprite at the solver location. Weight and normal arrows are calculated by the physics model rather than detected from the input image.')
frames=[]
for file,labeltext in [('frame0.png','t = 0.00 s'),('frame07.png','t = 0.70 s')]:
    img=Image.open(HERE/file);ww=(CW-12)/2;hh=ww*img.height/img.width
    frames.append([RLImage(str(HERE/file),width=ww,height=hh),Paragraph(labeltext,styles['small'])])
pair=Table([[frames[0][0],frames[1][0]],[frames[0][1],frames[1][1]]],colWidths=[CW/2,CW/2])
pair.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),0),('RIGHTPADDING',(0,0),(-1,-1),6),('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),4)]));story.append(pair)
p('Figure 7. Actual rendered frames. The block moves downhill to the right; the static ground, incline and printed angle remain registered to the photograph.','caption')
h('Measured rendering checks')
table(['Check','Measured result','Assessment'],[
 ('Frame-zero channel error','0.101 on a 0 to 255 scale','Pass; limit 2.0'),
 ('Pixels differing by over 16','0.157%','Pass; limit 0.5%'),
 ('Maximum anchor error','Effectively 0 px','Pass'),
 ('Background check error','3.637 channel levels','Pass; base limit 8'),
 ('Renderer degraded flag','False','Normal rendering path'),
],[177,169,CW-346])
p('These checks establish initial registration and a local reconstruction check. They do not certify every later frame or the physical interpretation. A faint lighter patch remains at the original block location on the textured photographed paper. This is visible during motion and is a current visual limitation, even though the frame-zero checks pass.','body')
p('Forces are displayed at the block: weight 49.05 N downward and normal reaction 42.48 N perpendicular to the incline. Friction and applied force are zero in the base case. An optional parallel-weight component must be understood as a decomposition of weight, not an additional force.','small')

# Page 8
page('Stage 10  Interaction and final verification')
p('<b>Input:</b> the scene, parameter bindings, trajectory and renderer. <b>Components:</b> the project <i>BindingEngine</i> and <i>MechanicsRenderer</i>, connected to browser controls. <b>Output:</b> a live view in which time and parameters update the augmentation and readouts together. Geometry bindings, including the incline angle, are locked until explicitly unlocked.')
pic('interactive_view.png',width=CW,maxheight=270,caption='Figure 8. Browser verification view using the project engine and renderer. This small test view demonstrates the interaction path; it is not a screenshot of the main application UI.')
table(['Executed check','Observed result'],[
 ('Increase mass from 5 to 10 kg','Normal force doubles to 84.96 N; a stays 4.905 m/s²'),
 ('Set both friction coefficients to 0.20','Downhill acceleration becomes 3.206 m/s²'),
 ('Play and reset','Time advances to 0.22 s; Reset restores 0.00 s'),
 ('Use textbook gravity 9.8 m/s²','Acceleration becomes 4.900 m/s²'),
],[185,CW-185])
p('<b>Timing evidence.</b> The mechanics analysis took 3.73 s, including detection 0.85 s, OCR 2.04 s and geometry 0.45 s. Total figure finding/routing plus analysis took 26.20 s in one fresh process. These are single-run observations, not benchmark averages; browser rendering is excluded.','small')
h('Conclusion and implementation sources')
p('The supplied diagram reaches a functioning augmented incline simulation with the correct mass, printed angle and textbook acceleration. Before treating animation distances and times as physical predictions, the user should confirm the assumed scale, starting state and gravity. The smooth-plane interpretation is supported by manual reading of the full question.','small')
p('Sources: supplied photograph, textbook page 124; local code snapshot 6edd4d0. Intake and routing: <i>backend/core/preprocess.py</i>, <i>backend/page/figures.py</i>. Recognition and scene construction: <i>backend/domains/mechanics/</i> engine.py, detect.py, fast_ocr.py, perception.py, associate.py, archetypes.py, evidence.py and readiness.py. Browser simulation and augmentation: <i>frontend/src/domains/mechanics/</i> archetypes/incline_block.ts, bindings.ts, mirror.ts, renderer.ts and background.ts.','small')

def decoration(c,doc):
    c.saveState()
    c.setFillColor(BLACK);c.setFont('Arial',8)
    c.drawString(48,H-30,'LIVING PHYSICS  |  IMAGE TO SIMULATION CASE STUDY')
    c.setFont('Arial',8);c.drawString(48,27,'26 November 2026  |  Inclined plane pipeline report')
    c.drawRightString(W-48,27,f'{doc.page} / 8')
    c.restoreState()

pdf = OUT / 'inclined_plane_pipeline_report.pdf'
doc = SimpleDocTemplate(str(pdf),pagesize=A4,rightMargin=48,leftMargin=48,topMargin=51,bottomMargin=46,title='From textbook diagram to interactive physics simulation',author='Living Physics project',subject='Executed pipeline trace for a 5 kg block on a 30 degree incline',pageCompression=1)
doc.build(story,onFirstPage=decoration,onLaterPages=decoration)
print(str(pdf))
