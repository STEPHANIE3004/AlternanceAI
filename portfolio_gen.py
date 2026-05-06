#!/usr/bin/env python3
"""Portfolio generator — NOVA DARK, version WOW."""
import json as _json, base64 as _b64, os as _os, sqlite3

def build_portfolio(db_path: str, photo_path: str = "") -> str:
    con = sqlite3.connect(db_path); con.row_factory = sqlite3.Row
    photo_src = ""
    if photo_path and _os.path.exists(photo_path):
        with open(photo_path,"rb") as _f:
            mime = "image/png" if photo_path.lower().endswith(".png") else "image/jpeg"
            photo_src = f"data:{mime};base64," + _b64.b64encode(_f.read()).decode()
    p = con.execute("SELECT * FROM profil LIMIT 1").fetchone()
    if p:
        nom=p["nom"] or "Vanelle Stéphanie MANGOUA DJOUSSEU"; email=p["email"] or ""
        telephone=p["telephone"] or ""; linkedin=p["linkedin"] or ""; github=p["github"] or ""
        localisation=p["localisation"] or "Île-de-France"; titre_poste=p["titre_poste"] or ""; bio=p["bio"] or ""
        def _parse(f):
            try: v=p[f]; return _json.loads(v) if v else []
            except: return []
        competences_blocs=_parse("competences_blocs"); soft_skills=_parse("soft_skills")
        langues=_parse("langues"); experiences_extra=_parse("experiences_extra")
        centres_interet=_parse("centres_interet"); formation=_parse("formation")
    else:
        nom="Vanelle Stéphanie MANGOUA DJOUSSEU"; email=titre_poste=bio=telephone=linkedin=github=""
        localisation="Île-de-France"
        competences_blocs=soft_skills=langues=experiences_extra=centres_interet=formation=[]
    rows=con.execute("SELECT * FROM projets ORDER BY date DESC").fetchall()
    projets=[]
    for r in rows:
        def _pj(field,_r=r):
            try: v=_r[field]; return _json.loads(v) if v else []
            except: return []
        projets.append({"titre":r["titre"] or "","date":r["date"] or "","contexte":r["contexte"] or "académique",
            "description":r["description"] or "","impact":r["impact"] or "","role":r["role"] or "",
            "technologies":_pj("technologies"),"lien":r["lien"] or ""})
    con.close()
    def esc(s): return str(s).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace('"','&quot;')
    prenom=nom.split()[0] if nom else "Stéphanie"
    initiales="".join(w[0].upper() for w in nom.split()[:2]) if nom else "VM"
    accroche=("Là où le firmware rencontre l'intelligence, là où les capteurs perçoivent le monde réel — "
              "c'est là que je construis. Étudiante ingénieure en Systèmes Embarqués &amp; IA à l'ESIEA, "
              "je recherche une <strong>alternance de 24 mois dès septembre 2026</strong> en robotique, "
              "vision par ordinateur ou systèmes embarqués — en Île-de-France ou partout en France.")
    if photo_src:
        hero_photo_html=(
            '<div class="photo-container"><div class="photo-glow"></div>'
            f'<img src="{photo_src}" alt="{esc(nom)}" class="hero-img">'
            '<div class="pb pb1"><span class="pb-dot"></span>C / C++</div>'
            '<div class="pb pb2">Python ⚡</div>'
            '<div class="pb pb3">STM32</div>'
            '<div class="pb pb4">OpenCV 👁</div>'
            '</div>')
    else:
        hero_photo_html=f'<div class="photo-container"><div class="photo-fallback">{initiales}</div></div>'
    cta_links=[]
    if email: cta_links.append(f'<a href="mailto:{esc(email)}" class="cta-btn cta-primary">✉ Me contacter</a>')
    if linkedin:
        url=linkedin if linkedin.startswith("http") else "https://"+linkedin
        cta_links.append(f'<a href="{esc(url)}" target="_blank" class="cta-btn cta-secondary">in LinkedIn</a>')
    if github:
        url=github if github.startswith("http") else "https://"+github
        cta_links.append(f'<a href="{esc(url)}" target="_blank" class="cta-btn cta-ghost">⌥ GitHub</a>')
    cta_html="\n".join(cta_links)
    fl=[]
    if email: fl.append(f'<a href="mailto:{esc(email)}" class="f-link">✉ {esc(email)}</a>')
    if telephone: fl.append(f'<a href="tel:{esc(telephone)}" class="f-link">📞 {esc(telephone)}</a>')
    if linkedin:
        url=linkedin if linkedin.startswith("http") else "https://"+linkedin
        fl.append(f'<a href="{esc(url)}" target="_blank" class="f-link">in LinkedIn</a>')
    if github:
        url=github if github.startswith("http") else "https://"+github
        fl.append(f'<a href="{esc(url)}" target="_blank" class="f-link">⌥ GitHub</a>')
    footer_links_html="\n".join(fl)
    nb_projets=len(projets); nb_pro=len([e for e in experiences_extra if e.get("type")=="professionnel"])
    nb_extra=len([e for e in experiences_extra if e.get("type")!="professionnel"]); nb_form=len(formation)
    stats_items=[(str(nb_projets),"Projets","#a78bfa"),(str(nb_pro),"Stage","#34d399"),
                 (str(nb_form),"Diplômes","#38bdf8"),(str(nb_extra),"Engagements","#f472b6")]
    stats_html="".join(
        f'<div class="stat-card" style="--sc:{c};"><div class="stat-val">{v}</div><div class="stat-lbl">{l}</div></div>'
        for v,l,c in stats_items)
    BLOC_COLORS={"langages":("#c4b5fd","#1e1040"),"systèmes":("#7dd3fc","#001e36"),"réseaux":("#67e8f9","#001e26"),
        "ia":("#d8b4fe","#1a0030"),"robotique":("#fde68a","#1e1600"),"automatisation":("#6ee7b7","#001e10"),
        "méthodes":("#fda4af","#1e0010"),"simulation":("#93c5fd","#001030"),"ide":("#a5b4fc","#10122a"),"autres":("#5eead4","#001a18")}
    DEF_COL=("#c4b5fd","#1e1040")
    skills_html=""
    for bloc in competences_blocs:
        t=bloc.get("titre",""); items=bloc.get("items",[])
        key=t.lower().split()[0] if t else ""; col,bg=BLOC_COLORS.get(key,DEF_COL)
        chips="".join(f'<span class="sk" style="color:{col};background:{bg};border-color:{col}33;">{esc(i)}</span>' for i in items if i)
        skills_html+=(f'<div class="skill-bloc" style="--bc:{col};">'
            f'<div class="skill-bloc-title" style="color:{col};">{esc(t)}</div>'
            f'<div class="sk-wrap">{chips}</div></div>')
    CTX={"académique":("#22d3ee","Académique","#003344"),"stage":("#a78bfa","Stage","#1a0035"),
         "perso":("#34d399","Perso","#003322"),"compétition":("#fbbf24","Compétition","#2a1800")}
    DEF_CTX=("#94a3b8","Autre","#101622")
    projs_html=""
    for pr in projets:
        ck=pr["contexte"].lower().strip() if pr["contexte"] else "académique"
        cc,cl,cbg=CTX.get(ck,DEF_CTX)
        techs="".join(f'<span class="tc">{esc(t)}</span>' for t in pr["technologies"] if t)
        imp=f'<div class="p-impact">✦ {esc(pr["impact"])}</div>' if pr["impact"] else ""
        lnk=f'<a href="{esc(pr["lien"])}" target="_blank" class="p-link">↗ Voir</a>' if pr["lien"] else ""
        desc=pr["description"]; desc=desc[:200]+"…" if len(desc)>200 else desc
        dt=f'<span class="p-date">{esc(pr["date"])}</span>' if pr["date"] else ""
        projs_html+=(f'<article class="p-card" style="--cc:{cc};">'
            f'<div class="p-top"><span class="p-ctx" style="color:{cc};background:{cbg};">{cl}</span>{dt}</div>'
            f'<h3 class="p-title">{esc(pr["titre"])}</h3>'
            f'<p class="p-desc">{esc(desc)}</p>{imp}'
            f'<div class="p-techs">{techs}</div><div class="p-foot">{lnk}</div></article>')
    def make_tl(e,accent=False):
        te=esc(e.get("titre","")); le=esc(e.get("lieu","") or e.get("entreprise",""))
        pe=esc(e.get("periode","") or e.get("dates","")); de=esc(e.get("description",""))
        te_list=e.get("technologies",[]) or []
        tc="".join(f'<span class="tc">{esc(t)}</span>' for t in te_list if t)
        dot="tl-dot-accent" if accent else "tl-dot"
        db=f'<p class="tl-desc">{de}</p>' if de else ""
        tb=f'<div class="tl-tc">{tc}</div>' if tc else ""
        return (f'<div class="tl-item"><div class="tl-left"><div class="{dot}"></div><div class="tl-vline"></div></div>'
            f'<div class="tl-card"><div class="tl-row"><span class="tl-title">{te}</span>'
            f'<span class="tl-period">{pe}</span></div>'
            f'<div class="tl-lieu">{le}</div>{db}{tb}</div></div>')
    exp_pro_html="".join(make_tl(e,True) for e in experiences_extra if e.get("type")=="professionnel")
    exp_extra_html="".join(make_tl(e,False) for e in experiences_extra if e.get("type")!="professionnel")
    form_html=""
    for f in formation:
        dip=esc(f.get("diplome","") or f.get("titre","")); eco=esc(f.get("ecole","") or f.get("etablissement",""))
        ann=esc(f.get("annee","") or f.get("dates","") or f.get("date",""))
        form_html+=(f'<div class="tl-item"><div class="tl-left"><div class="tl-dot-form"></div><div class="tl-vline"></div></div>'
            f'<div class="tl-card"><div class="tl-row"><span class="tl-title">{dip}</span>'
            f'<span class="tl-period">{ann}</span></div><div class="tl-lieu">{eco}</div></div></div>')
    soft_chips="".join(f'<span class="chip-soft">{esc(s)}</span>' for s in soft_skills if s)
    interet_chips="".join(f'<span class="chip-int">{esc(i)}</span>' for i in centres_interet if i)
    lang_cards="".join(
        f'<div class="lang-card"><div class="lg-name">{esc(l.get("langue",l) if isinstance(l,dict) else l)}</div>'
        f'<div class="lg-lv">{esc(l.get("niveau","") if isinstance(l,dict) else "")}</div></div>'
        for l in langues)
    # Sections
    sec_skills=""
    if skills_html:
        sec_skills=('<section id="competences" class="sec"><div class="wrap">'
            '<div class="sec-head"><span class="sec-tag">Hard Skills</span>'
            '<h2 class="sec-title">Compétences techniques</h2></div>'
            '<div class="skills-grid">'+skills_html+'</div></div></section>')
    sec_projets=""
    if projs_html:
        sec_projets=('<section id="projets" class="sec sec-dark"><div class="wrap">'
            '<div class="sec-head"><span class="sec-tag">Réalisations</span>'
            '<h2 class="sec-title">Projets techniques</h2>'
            '<p class="sec-sub">12 projets — robotique, IA embarquée, systèmes temps réel &amp; software</p></div>'
            '<div class="proj-grid">'+projs_html+'</div></div></section>')
    sec_exp=""
    if exp_pro_html or exp_extra_html:
        pro_blk=("" if not exp_pro_html else
            '<div class="exp-col"><div class="exp-sub-head"><span class="exp-icon">💼</span>Expérience professionnelle</div>'
            '<div class="tl">'+exp_pro_html+'</div></div>')
        ext_blk=("" if not exp_extra_html else
            '<div class="exp-col"><div class="exp-sub-head"><span class="exp-icon">🎯</span>Expériences extrascolaires</div>'
            '<div class="tl">'+exp_extra_html+'</div></div>')
        sec_exp=('<section id="experiences" class="sec"><div class="wrap">'
            '<div class="sec-head"><span class="sec-tag">Parcours</span><h2 class="sec-title">Expériences</h2></div>'
            '<div class="exp-grid">'+pro_blk+ext_blk+'</div></div></section>')
    sec_form=""
    if form_html:
        sec_form=('<section id="formation" class="sec sec-dark"><div class="wrap">'
            '<div class="sec-head"><span class="sec-tag">Académique</span><h2 class="sec-title">Formation</h2></div>'
            '<div class="tl">'+form_html+'</div></div></section>')
    bot_parts=[]
    if soft_chips: bot_parts.append('<div class="bot-card"><div class="bot-title">⭐ Soft Skills</div><div class="bot-chips">'+soft_chips+'</div></div>')
    if lang_cards: bot_parts.append('<div class="bot-card"><div class="bot-title">🌍 Langues</div><div class="lang-grid">'+lang_cards+'</div></div>')
    if interet_chips: bot_parts.append('<div class="bot-card"><div class="bot-title">❤ Centres d\'intérêt</div><div class="bot-chips">'+interet_chips+'</div></div>')
    sec_bottom=""
    if bot_parts:
        sec_bottom='<section class="sec"><div class="wrap"><div class="bot-grid">'+"".join(bot_parts)+'</div></div></section>'
    # Inline CSS (long but self-contained)
    CSS="""
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0;}
html{scroll-behavior:smooth;}
body{font-family:'Inter',system-ui,sans-serif;background:#05080f;color:#eef2ff;line-height:1.65;overflow-x:hidden;}
h1,h2,h3,h4{font-family:'Space Grotesk',sans-serif;font-weight:700;}
a{color:inherit;text-decoration:none;}
::-webkit-scrollbar{width:5px;}
::-webkit-scrollbar-track{background:#05080f;}
::-webkit-scrollbar-thumb{background:#1e3050;border-radius:3px;}
.nav{position:fixed;top:0;left:0;right:0;z-index:200;height:60px;padding:0 48px;display:flex;align-items:center;justify-content:space-between;background:rgba(5,8,15,0.85);backdrop-filter:blur(24px);border-bottom:1px solid rgba(255,255,255,0.05);}
.nav-logo{font-family:'Space Grotesk',sans-serif;font-weight:800;font-size:1rem;letter-spacing:.04em;background:linear-gradient(90deg,#a78bfa,#22d3ee);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;}
.nav-menu{display:flex;gap:28px;list-style:none;}
.nav-menu a{font-size:0.82rem;color:#8a9cc5;font-weight:500;transition:color .2s;letter-spacing:.02em;}
.nav-menu a:hover{color:#eef2ff;}
.nav-open{background:linear-gradient(135deg,#7c3aed,#2563eb);color:#fff !important;padding:7px 20px;border-radius:99px;font-weight:600;font-size:0.8rem;transition:opacity .2s !important;box-shadow:0 0 20px rgba(124,58,237,0.35);}
.nav-open:hover{opacity:0.85;}
.hero{min-height:100vh;padding:80px 48px 60px;display:flex;align-items:center;position:relative;overflow:hidden;}
.hero::before{content:'';position:absolute;inset:0;pointer-events:none;background:radial-gradient(ellipse 50% 70% at 80% 50%,rgba(124,58,237,0.12) 0%,transparent 55%),radial-gradient(ellipse 40% 50% at 20% 30%,rgba(6,182,212,0.07) 0%,transparent 55%),radial-gradient(ellipse 60% 40% at 50% 90%,rgba(37,99,235,0.06) 0%,transparent 50%);}
.hero::after{content:'';position:absolute;inset:0;pointer-events:none;background-image:linear-gradient(rgba(255,255,255,0.015) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,0.015) 1px,transparent 1px);background-size:60px 60px;mask-image:radial-gradient(ellipse at center,black 0%,transparent 70%);}
.hero-inner{max-width:1200px;margin:0 auto;width:100%;display:grid;grid-template-columns:1fr 440px;gap:64px;align-items:center;position:relative;z-index:1;}
.hero-avail{display:inline-flex;align-items:center;gap:10px;background:rgba(16,185,129,0.08);border:1px solid rgba(16,185,129,0.25);color:#34d399;padding:6px 18px;border-radius:99px;font-size:0.75rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;margin-bottom:28px;}
.avail-dot{width:8px;height:8px;border-radius:50%;background:#34d399;animation:blink 2s ease-in-out infinite;}
@keyframes blink{0%,100%{box-shadow:0 0 0 0 rgba(52,211,153,0.4);}50%{box-shadow:0 0 0 8px rgba(52,211,153,0);}}
.hero-name{font-size:3.2rem;font-weight:800;line-height:1.05;letter-spacing:-.03em;margin-bottom:14px;background:linear-gradient(135deg,#ffffff 0%,#c4b5fd 40%,#67e8f9 80%,#a5f3fc 100%);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;}
.hero-role{font-size:1.05rem;color:#a78bfa;font-weight:500;margin-bottom:6px;}
.hero-loc{font-size:0.85rem;color:#4a5a7a;margin-bottom:28px;}
.hero-accroche{font-size:0.97rem;color:#8a9cc5;line-height:1.8;max-width:520px;margin-bottom:36px;border-left:2px solid #7c3aed;padding-left:16px;}
.hero-accroche strong{color:#c4b5fd;font-weight:600;}
.hero-ctas{display:flex;flex-wrap:wrap;gap:12px;}
.cta-btn{display:inline-flex;align-items:center;gap:8px;padding:11px 26px;border-radius:99px;font-size:0.87rem;font-weight:600;transition:all .25s;cursor:pointer;}
.cta-primary{background:linear-gradient(135deg,#7c3aed,#2563eb);color:#fff;box-shadow:0 4px 24px rgba(124,58,237,0.4);}
.cta-primary:hover{transform:translateY(-2px);box-shadow:0 8px 32px rgba(124,58,237,0.5);}
.cta-secondary{background:rgba(10,22,50,0.8);color:#a78bfa;border:1px solid rgba(167,139,250,0.35);}
.cta-secondary:hover{border-color:#a78bfa;background:rgba(124,58,237,0.1);}
.cta-ghost{background:transparent;color:#8a9cc5;border:1px solid rgba(255,255,255,0.1);}
.cta-ghost:hover{border-color:rgba(255,255,255,0.25);color:#eef2ff;}
.hero-right{display:flex;justify-content:center;align-items:center;}
.photo-container{position:relative;width:380px;height:440px;}
.photo-glow{position:absolute;inset:-20px;background:radial-gradient(circle,rgba(124,58,237,0.25) 0%,transparent 65%);animation:glow-pulse 3s ease-in-out infinite;pointer-events:none;}
@keyframes glow-pulse{0%,100%{opacity:0.6;transform:scale(1);}50%{opacity:1;transform:scale(1.05);}}
.hero-img{width:340px;height:420px;object-fit:cover;object-position:center top;border-radius:60% 40% 55% 45% / 50% 50% 50% 50%;border:2px solid rgba(167,139,250,0.3);box-shadow:0 0 60px rgba(124,58,237,0.2),0 24px 64px rgba(0,0,0,0.6);animation:morph-shape 10s ease-in-out infinite;position:relative;z-index:1;}
@keyframes morph-shape{0%,100%{border-radius:60% 40% 55% 45% / 50% 50% 50% 50%;}25%{border-radius:45% 55% 40% 60% / 55% 45% 55% 45%;}50%{border-radius:50% 50% 60% 40% / 40% 60% 40% 60%;}75%{border-radius:55% 45% 50% 50% / 60% 40% 60% 40%;}}
.photo-fallback{width:340px;height:420px;background:linear-gradient(135deg,#7c3aed,#2563eb);border-radius:60% 40% 55% 45% / 50% 50% 50% 50%;display:flex;align-items:center;justify-content:center;font-size:4rem;font-weight:800;color:rgba(255,255,255,0.9);animation:morph-shape 10s ease-in-out infinite;}
.pb{position:absolute;background:rgba(10,18,40,0.92);border:1px solid rgba(255,255,255,0.1);backdrop-filter:blur(12px);color:#c4b5fd;font-size:0.72rem;font-weight:700;padding:7px 14px;border-radius:99px;font-family:'Space Grotesk',sans-serif;white-space:nowrap;z-index:2;animation:float-y 3s ease-in-out infinite;}
.pb1{top:8%;left:-12%;animation-delay:0s;color:#c4b5fd;border-color:rgba(196,181,253,0.3);}
.pb2{top:28%;right:-8%;animation-delay:.6s;color:#67e8f9;border-color:rgba(103,232,249,0.3);}
.pb3{bottom:28%;left:-14%;animation-delay:1.1s;color:#fde68a;border-color:rgba(253,230,138,0.3);}
.pb4{bottom:12%;right:-10%;animation-delay:1.7s;color:#6ee7b7;border-color:rgba(110,231,183,0.3);}
.pb-dot{display:inline-block;width:6px;height:6px;border-radius:50%;background:#34d399;margin-right:6px;animation:blink 2s infinite;}
@keyframes float-y{0%,100%{transform:translateY(0);}50%{transform:translateY(-10px);}}
.stats-bar{padding:40px 48px;background:linear-gradient(180deg,rgba(10,18,40,0.95) 0%,rgba(5,8,15,0.95) 100%);border-top:1px solid rgba(255,255,255,0.04);border-bottom:1px solid rgba(255,255,255,0.04);}
.stats-inner{max-width:1200px;margin:0 auto;display:flex;gap:0;justify-content:center;align-items:center;flex-wrap:wrap;}
.stat-card{text-align:center;padding:0 56px;border-right:1px solid rgba(255,255,255,0.06);}
.stat-card:last-child{border-right:none;}
.stat-val{font-family:'Space Grotesk',sans-serif;font-size:2.8rem;font-weight:800;color:var(--sc,#a78bfa);line-height:1;margin-bottom:6px;text-shadow:0 0 30px currentColor;}
.stat-lbl{font-size:0.72rem;color:#4a5a7a;text-transform:uppercase;letter-spacing:.12em;font-weight:600;}
.sec{padding:100px 0;}.sec-dark{background:rgba(10,18,40,0.5);}
.wrap{max-width:1200px;margin:0 auto;padding:0 48px;}
.sec-head{text-align:center;margin-bottom:60px;}
.sec-tag{display:inline-block;font-size:0.68rem;font-weight:800;letter-spacing:.16em;text-transform:uppercase;color:#a78bfa;background:rgba(167,139,250,0.08);border:1px solid rgba(167,139,250,0.2);padding:4px 16px;border-radius:99px;margin-bottom:14px;}
.sec-title{font-size:2.4rem;font-weight:800;color:#eef2ff;letter-spacing:-.02em;margin-bottom:12px;}
.sec-sub{font-size:0.92rem;color:#4a5a7a;max-width:520px;margin:0 auto;}
.skills-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px;}
.skill-bloc{background:rgba(10,18,40,0.8);border:1px solid rgba(255,255,255,0.05);border-top:2px solid var(--bc,#a78bfa);border-radius:14px;padding:20px;transition:transform .2s,box-shadow .2s;}
.skill-bloc:hover{transform:translateY(-4px);box-shadow:0 16px 40px rgba(0,0,0,0.5);}
.skill-bloc-title{font-size:0.7rem;font-weight:800;letter-spacing:.1em;text-transform:uppercase;margin-bottom:14px;}
.sk-wrap{display:flex;flex-wrap:wrap;gap:6px;}
.sk{border:1px solid;border-radius:6px;padding:3px 10px;font-size:0.7rem;font-family:'Consolas',monospace;transition:opacity .15s;}
.sk:hover{opacity:0.7;}
.proj-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:18px;}
.p-card{background:rgba(10,18,40,0.9);border:1px solid rgba(255,255,255,0.05);border-radius:16px;padding:24px;display:flex;flex-direction:column;gap:10px;position:relative;overflow:hidden;transition:transform .25s,box-shadow .25s,border-color .25s;}
.p-card::before{content:'';position:absolute;top:0;left:0;right:0;height:2px;background:linear-gradient(90deg,var(--cc,#a78bfa) 0%,transparent 100%);}
.p-card:hover{transform:translateY(-6px);box-shadow:0 20px 60px rgba(0,0,0,0.6),0 0 0 1px var(--cc,#a78bfa) inset;border-color:var(--cc,#a78bfa);}
.p-top{display:flex;justify-content:space-between;align-items:center;}
.p-ctx{font-size:0.63rem;font-weight:800;letter-spacing:.1em;text-transform:uppercase;padding:3px 10px;border-radius:99px;}
.p-date{font-size:0.68rem;color:#4a5a7a;font-family:'Consolas',monospace;}
.p-title{font-family:'Space Grotesk',sans-serif;font-size:1rem;font-weight:700;color:#eef2ff;line-height:1.3;}
.p-desc{font-size:0.8rem;color:#8a9cc5;line-height:1.65;flex:1;}
.p-impact{font-size:0.78rem;color:#34d399;font-style:italic;display:flex;align-items:flex-start;gap:6px;}
.p-techs{display:flex;flex-wrap:wrap;gap:5px;}
.tc{background:rgba(26,40,70,0.9);border:1px solid rgba(255,255,255,0.07);color:#4a5a7a;border-radius:5px;padding:2px 8px;font-size:0.67rem;font-family:'Consolas',monospace;}
.p-foot{margin-top:auto;}
.p-link{display:inline-flex;align-items:center;gap:5px;font-size:0.75rem;color:#a78bfa;border:1px solid rgba(167,139,250,0.25);border-radius:7px;padding:4px 12px;transition:all .2s;}
.p-link:hover{background:rgba(124,58,237,0.15);border-color:#a78bfa;}
.tl{display:flex;flex-direction:column;}
.tl-item{display:grid;grid-template-columns:20px 1fr;gap:0 18px;}
.tl-left{display:flex;flex-direction:column;align-items:center;}
.tl-dot,.tl-dot-accent,.tl-dot-form{width:12px;height:12px;border-radius:50%;flex-shrink:0;margin-top:8px;z-index:1;transition:all .2s;}
.tl-dot{background:#1e3050;border:2px solid #0a1830;}
.tl-dot-accent{background:#a78bfa;box-shadow:0 0 14px rgba(167,139,250,0.5);}
.tl-dot-form{background:#38bdf8;box-shadow:0 0 14px rgba(56,189,248,0.4);}
.tl-item:hover .tl-dot{background:#a78bfa;}
.tl-vline{width:1px;background:rgba(255,255,255,0.05);flex:1;margin:3px 0;min-height:16px;}
.tl-card{background:rgba(10,18,40,0.8);border:1px solid rgba(255,255,255,0.06);border-radius:14px;padding:18px 20px;margin-bottom:14px;transition:border-color .2s;}
.tl-item:hover .tl-card{border-color:rgba(255,255,255,0.1);}
.tl-row{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:8px;margin-bottom:4px;}
.tl-title{font-family:'Space Grotesk',sans-serif;font-size:0.93rem;font-weight:700;color:#eef2ff;}
.tl-period{font-size:0.68rem;color:#a78bfa;background:rgba(167,139,250,0.08);border:1px solid rgba(167,139,250,0.2);padding:2px 10px;border-radius:99px;font-family:'Consolas',monospace;white-space:nowrap;}
.tl-lieu{font-size:0.78rem;color:#4a5a7a;margin-bottom:8px;}
.tl-desc{font-size:0.8rem;color:#8a9cc5;line-height:1.7;}
.tl-tc{display:flex;flex-wrap:wrap;gap:5px;margin-top:10px;}
.exp-grid{display:grid;grid-template-columns:1fr 1fr;gap:48px;align-items:start;}
.exp-sub-head{display:flex;align-items:center;gap:10px;font-family:'Space Grotesk',sans-serif;font-size:1.1rem;font-weight:700;color:#eef2ff;margin-bottom:24px;padding-bottom:14px;border-bottom:1px solid rgba(255,255,255,0.06);}
.exp-icon{font-size:1.2rem;}
.bot-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:20px;}
.bot-card{background:rgba(10,18,40,0.8);border:1px solid rgba(255,255,255,0.05);border-radius:16px;padding:24px;}
.bot-title{font-size:0.78rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#4a5a7a;margin-bottom:16px;display:flex;align-items:center;gap:8px;}
.bot-chips{display:flex;flex-wrap:wrap;gap:8px;}
.chip-soft{background:rgba(245,158,11,0.07);border:1px solid rgba(245,158,11,0.2);color:#fde68a;border-radius:8px;padding:5px 12px;font-size:0.77rem;}
.chip-int{background:rgba(16,185,129,0.07);border:1px solid rgba(16,185,129,0.2);color:#6ee7b7;border-radius:8px;padding:5px 12px;font-size:0.77rem;}
.lang-grid{display:flex;flex-wrap:wrap;gap:10px;}
.lang-card{background:rgba(5,8,15,0.8);border:1px solid rgba(255,255,255,0.07);border-radius:10px;padding:10px 16px;min-width:120px;}
.lg-name{font-weight:700;font-size:0.88rem;color:#eef2ff;}
.lg-lv{font-size:0.7rem;color:#a78bfa;background:rgba(167,139,250,0.08);display:inline-block;padding:1px 8px;border-radius:4px;margin-top:3px;}
.footer{background:rgba(10,18,40,0.95);border-top:1px solid rgba(255,255,255,0.04);padding:60px 48px;text-align:center;}
.f-name{font-family:'Space Grotesk',sans-serif;font-size:1.6rem;font-weight:800;background:linear-gradient(135deg,#c4b5fd,#67e8f9);-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text;margin-bottom:6px;}
.f-role{font-size:0.85rem;color:#4a5a7a;margin-bottom:28px;}
.f-links{display:flex;flex-wrap:wrap;gap:14px;justify-content:center;margin-bottom:28px;}
.f-link{font-size:0.82rem;color:#8a9cc5;border:1px solid rgba(255,255,255,0.07);border-radius:99px;padding:7px 20px;transition:all .2s;}
.f-link:hover{border-color:#a78bfa;color:#c4b5fd;}
.f-copy{font-size:0.7rem;color:#2a3550;}
.reveal{opacity:0;transform:translateY(28px);transition:opacity .65s cubic-bezier(.2,.8,.3,1),transform .65s cubic-bezier(.2,.8,.3,1);}
.reveal.visible{opacity:1;transform:none;}
@media(max-width:1000px){.hero-inner{grid-template-columns:1fr;gap:48px;text-align:center;}.hero-accroche{margin:0 auto 36px;}.hero-ctas{justify-content:center;}.hero-right{justify-content:center;}.photo-container{width:280px;height:340px;}.hero-img,.photo-fallback{width:260px;height:320px;}.exp-grid{grid-template-columns:1fr;}.nav-menu{display:none;}.stat-card{padding:0 28px;border-right:none;border-bottom:1px solid rgba(255,255,255,0.06);}.stats-inner{flex-direction:column;}}
@media(max-width:600px){.hero{padding:80px 24px 50px;}.hero-name{font-size:2.2rem;}.proj-grid{grid-template-columns:1fr;}.skills-grid{grid-template-columns:1fr;}.wrap{padding:0 20px;}.nav{padding:0 24px;}.footer{padding:40px 24px;}.pb{display:none;}}
"""
    JS="""
const io=new IntersectionObserver((entries)=>{entries.forEach(e=>{if(e.isIntersecting)e.target.classList.add('visible');});},{threshold:0.08});
document.querySelectorAll('.skill-bloc,.p-card,.tl-item,.bot-card,.stat-card').forEach(el=>{el.classList.add('reveal');io.observe(el);});
const secs=document.querySelectorAll('section[id]');const nls=document.querySelectorAll('.nav-menu a');
window.addEventListener('scroll',()=>{let cur='';secs.forEach(s=>{if(window.scrollY>=s.offsetTop-80)cur=s.id;});nls.forEach(a=>{a.style.color=a.getAttribute('href')==='#'+cur?'#eef2ff':'';});});
"""
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(nom)} — Portfolio</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@300;400;500;600;700;800&family=Inter:wght@300;400;500;600&display=swap" rel="stylesheet">
<style>{CSS}</style>
</head>
<body>
<nav class="nav">
  <div class="nav-logo">S.Mangoua</div>
  <ul class="nav-menu">
    <li><a href="#competences">Skills</a></li>
    <li><a href="#projets">Projets</a></li>
    <li><a href="#experiences">Expériences</a></li>
    <li><a href="#formation">Formation</a></li>
    <li><a href="#contact" class="nav-open">Contact</a></li>
  </ul>
</nav>
<section class="hero" id="home">
  <div class="hero-inner">
    <div class="hero-left">
      <div class="hero-avail"><span class="avail-dot"></span>Disponible — Alternance Sept. 2026</div>
      <h1 class="hero-name">{esc(nom)}</h1>
      <div class="hero-role">{esc(titre_poste)}</div>
      <div class="hero-loc">📍 {esc(localisation)}</div>
      <p class="hero-accroche">{accroche}</p>
      <div class="hero-ctas">{cta_html}</div>
    </div>
    <div class="hero-right">{hero_photo_html}</div>
  </div>
</section>
<div class="stats-bar"><div class="stats-inner">{stats_html}</div></div>
{sec_skills}
{sec_projets}
{sec_exp}
{sec_form}
{sec_bottom}
<footer class="footer" id="contact">
  <div class="f-name">{esc(nom)}</div>
  <div class="f-role">{esc(titre_poste)}</div>
  <div class="f-links">{footer_links_html}</div>
  <div class="f-copy">Portfolio AlternanceAI · {esc(localisation)}</div>
</footer>
<script>{JS}</script>
</body>
</html>"""

if __name__ == "__main__":
    base="/sessions/busy-nifty-euler/mnt/AlternanceAI"
    html=build_portfolio(db_path=_os.path.join(base,"data/alternance.db"),photo_path=_os.path.join(base,"static/photo_profil.jpg"))
    out=_os.path.join(base,"data/portfolio.html")
    with open(out,"w",encoding="utf-8") as f: f.write(html)
    print(f"Portfolio généré: {len(html):,} chars")
