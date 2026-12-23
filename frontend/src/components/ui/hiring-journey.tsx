"use client";

import Link from "next/link";
import { useId, useState } from "react";
import { Brand } from "./brand";
import "./hiring-journey.css";

const chapters = [
  { label: "Vacancy draft", title: "It starts with", emphasis: "a role.", copy: "A hiring team puts the work into words and defines what good looks like." },
  { label: "Application", title: "A resume", emphasis: "arrives.", copy: "A candidate sends in their experience and the application joins the vacancy." },
  { label: "Screening", title: "Read the", emphasis: "evidence.", copy: "Each resume is read against the scorecard, with quotes to show what supports each rating." },
  { label: "Shortlist", title: "Build the", emphasis: "shortlist.", copy: "The team compares the evidence and chooses who to meet." },
  { label: "Interview", title: "Meet the", emphasis: "person.", copy: "An interview gives both sides room to ask questions and go beyond the resume." },
  { label: "Offer", title: "Make the", emphasis: "offer.", copy: "The team puts its decision in writing and invites the candidate to join." },
];

function Materials({ id }: { id: string }) {
  return <defs>
    <linearGradient id={id+"-paper"} x2="0.75" y2="1"><stop stopColor="#fff9e9"/><stop offset=".65" stopColor="#f3e7d6"/><stop offset="1" stopColor="#d6bace"/></linearGradient>
    <linearGradient id={id+"-glass"} x2="0.8" y2="1"><stop stopColor="#a898dc"/><stop offset=".42" stopColor="#67578c"/><stop offset="1" stopColor="#403656"/></linearGradient>
    <linearGradient id={id+"-brass"} x1="0" y1="0" x2="0" y2="1"><stop stopColor="#fff1bc"/><stop offset=".28" stopColor="#ffd993"/><stop offset=".6" stopColor="#db9a55"/><stop offset="1" stopColor="#95604a"/></linearGradient>
    <linearGradient id={id+"-beam"} x2="0" y2="1"><stop stopColor="#89fbe4" stopOpacity="0"/><stop offset="1" stopColor="#89fbe4" stopOpacity=".65"/></linearGradient>
    <pattern id={id+"-grain"} width="6" height="7" patternUnits="userSpaceOnUse"><circle cx=".8" cy="2" r=".55" fill="#553547" opacity=".16"/><circle cx="4.5" cy="5" r=".4" fill="#fffaf0"/></pattern>
    <radialGradient id={id+"-pool"}><stop stopColor="#ab8bea" stopOpacity=".28"/><stop offset="1" stopColor="#a891ec" stopOpacity="0"/></radialGradient>
  </defs>;
}

function Sheet({ id, width, height }: { id: string; width: number; height: number }) {
  return <>
    <rect x="4" y="5" width={width} height={height} rx="5" fill="#170f2c" opacity=".45"/>
    <rect y="2" width={width} height={height} rx="5" fill="#ab95aa"/>
    <rect width={width} height={height} rx="5" fill={`url(#${id}-paper)`} stroke="#fff0da"/>
    <rect width={width} height={height} rx="5" fill={`url(#${id}-grain)`}/>
  </>;
}

function Portrait({ variant = 0 }: { variant?: number }) {
  const colors = [["#dbb1c9","#ad7058","#302538","#715582"],["#b2dcd4","#cf9673","#40323b","#366c71"],["#f5cf8d","#925b46","#302535","#9f5e4b"]][variant];
  return <svg x="-29" y="-29" width="58" height="58" viewBox="0 0 58 58" overflow="hidden" aria-hidden>
    <rect width="58" height="58" rx="4" fill={colors[0]}/>
    <path d="M0 49 49 0m-26 58 35-35" stroke="white" strokeOpacity=".22" strokeWidth="6"/>
    <path d="M2 62q3-19 20-24h13q18 4 22 24" fill={colors[3]}/>
    <path d="m22 39 7 9 7-9-3-4v-6h-9v6z" fill={colors[1]}/>
    <path d="M17 19q0-13 12-13 14 0 14 13l-2 10q-4 10-11 10-8 0-12-11z" fill={colors[1]}/>
    <path d={["M15 26q-6-19 6-22 19-9 23 10l-1 11-4-11q-10 6-20 3l-1 10z","M15 23q-3-12 4-17t18-1q9 4 6 18l-5-10q-11 2-18-3l-3 14z","M14 23q-5-5-1-10-1-7 6-8 3-6 10-3 7-4 10 2 9 0 7 8 5 5-2 12l-4-10q-7 4-20 2l-3 9z"][variant]} fill={colors[2]}/>
    <path d="m21 39 8 9-4 5-7-12m18-2-7 9 4 5 6-12" fill="white" opacity=".65"/>
  </svg>;
}

function Resume({ id, variant = 0 }: { id: string; variant?: number }) {
  return <g><Sheet id={id} width={108} height={137}/>
    <g transform="translate(27 33) scale(.56)"><Portrait variant={variant}/></g>
    <path d="M51 25h39m-39 8h30" stroke="#57465d" strokeWidth="3" strokeLinecap="round"/>
    <path d="M13 60h82" stroke="#b9a4ad"/>
    <path d="M13 74h69m-69 9h78m-78 9h52m-52 15h76m-76 9h61" stroke="#988695" strokeWidth="2.5" strokeLinecap="round"/>
  </g>;
}

function Draft({ id }: { id: string }) {
  return <g transform="translate(193 48) rotate(-8 100 88)">
    <g transform="translate(-20 14) rotate(-5 100 80)"><rect width="202" height="164" rx="6" fill={`url(#${id}-glass)`} stroke="#baa5d7"/><path d="M9 14v138" stroke="#ded1e8" strokeDasharray="2 5"/></g>
    <Sheet id={id} width={205} height={164}/>
    <text x="17" y="22" className="folio-imprint">WEHIRE  /  VACANCY</text>
    <path d="M17 31h170" stroke="#beacb1"/>
    <text x="16" y="61" className="folio-print-title">Role brief</text>
    <path d="M18 79h87m-87 9h120" stroke="#988597" strokeWidth="3" strokeLinecap="round"/>
    <path d="M18 111h8v8h-8zm0 19h8v8h-8z" stroke="#907b91" fill="none"/>
    <path className="folio-write" d="m19 114 3 3 6-8m7 6h103m-119 17 3 3 6-8m7 6h64" stroke="#6f547f" strokeWidth="2.8" strokeLinecap="round" fill="none" pathLength="1"/>
    <g className="folio-pencil"><g transform="translate(102 132) rotate(-38)">
      <path d="m0 0 16-6h102q4 0 4 6t-4 6H16z" fill={`url(#${id}-brass)`} stroke="#855e50"/>
      <path d="m0 0 16-6v12z" fill="#f1c7a0"/><path d="m0 0 6-2v4z" fill="#473347"/>
      <path d="M18-2h91" stroke="#fff3ba" strokeWidth="1.5"/><path d="M109-6V6m4-12V6" stroke="#80594e"/>
    </g></g>
  </g>;
}

function Submission({ id }: { id: string }) {
  return <>
    <path d="M91 154q45-92 133-42" fill="none" stroke="#d6b999" strokeDasharray="3 6"/>
    <g transform="translate(268 89) rotate(-6 72 60)">
      <path d="M-13 38 77-14l89 52v92H-13z" fill={`url(#${id}-glass)`} stroke="#c4b0ee"/>
      <g className="folio-deliver"><g transform="translate(25 -28) rotate(5 54 70)"><Resume id={id}/></g></g>
      <path d="M-13 38 76 86l90-48v92H-13z" fill={`url(#${id}-glass)`} stroke="#dbccf6"/>
      <path d="m-13 129 70-58m109 58-69-57" stroke="#c2aadf" fill="none"/>
      <g className="folio-arrival"><circle cx="76" cy="86" r="15" fill="#b6e7d4"/><path d="m69 86 5 5 10-11" stroke="#3a645d" strokeWidth="3" fill="none"/></g>
    </g>
  </>;
}

function Screening({ id }: { id: string }) {
  return <>
    <g transform="translate(133 69) rotate(-13 54 65)"><Resume id={id} variant={2}/></g>
    <g transform="translate(204 50) rotate(-4 54 65)"><Resume id={id} variant={1}/></g>
    <g transform="translate(288 39) rotate(6 54 65) scale(1.18)">
      <Resume id={id}/>
      <g className="folio-scanner"><rect x="2" y="42" width="104" height="42" fill={`url(#${id}-beam)`}/><path d="M-5 84h118" stroke="#50bba7" strokeWidth="2"/></g>
      <path className="folio-evidence" d="M13 92h52m-52 15h76" stroke="#329c87" strokeWidth="6" opacity=".55"/>
    </g>
  </>;
}

function Shortlist({ id }: { id: string }) {
  return <>{[-1,1,0].map((position,i) => <g key={position} transform={`translate(${290+position*91} ${131+Math.abs(position)*9}) rotate(${position*13})`}>
    <g className={position<0?"folio-left-card":position>0?"folio-right-card":"folio-picked"}>
      <g transform="translate(-54 -73)"><Sheet id={id} width={108} height={140}/></g>
      <g transform="translate(0 -24) scale(1.12)"><Portrait variant={i}/></g>
      <path d="M-31 27h62m-54 10h45" stroke="#998399" strokeWidth="3" strokeLinecap="round"/>
      {position===0 && <g className="folio-arrival"><path d="M23-73h20v35L33-45l-10 7z" fill="#8560b0"/><path d="m28-60 4 4 6-8" fill="none" stroke="#fff2ce" strokeWidth="2"/></g>}
    </g>
  </g>)}</>;
}

function Interview({ id }: { id: string }) {
  return <g transform="translate(138 53) rotate(-3 153 76)">
    <rect x="2" y="6" width="304" height="153" rx="11" fill="#30253e"/>
    <rect width="304" height="153" rx="11" fill={`url(#${id}-glass)`} stroke="#dbc7f2"/>
    <path d="M0 24h304" stroke="#c7b4dd" opacity=".65"/>
    {[13,21,29].map((x,i)=><circle key={x} cx={x} cy="13" r="2" fill={["#f7d49b","#c6b7dd","#b4ecdb"][i]}/>)}
    {[0,1].map(i=><g key={i} transform={`translate(${80+i*143} 82)`}>
      <rect x="-66" y="-48" width="132" height="96" rx="6" fill={i?"#33464e":"#4e3c59"}/>
      <g transform="scale(1.32)"><Portrait variant={i}/></g>
      <rect className={i?"folio-respond":"folio-speak"} x="-66" y="-48" width="132" height="96" rx="6" fill="none" stroke="#a3ebce" strokeWidth="2"/>
      <path className={i?"folio-respond":"folio-speak"} d="M43 33v4m4-8v12m4-10v8m4-6v4" stroke="#c0ffdd" strokeWidth="2.5" strokeLinecap="round"/>
    </g>)}
    <path d="M126 143h52" stroke="#e0ccef" strokeWidth="3" strokeLinecap="round"/>
    <path d="M-13 156h330l-14 8H2z" fill={`url(#${id}-glass)`} stroke="#b6a6cb"/>
  </g>;
}

function Offer({ id }: { id: string }) {
  return <g transform="translate(180 45) rotate(-6 110 85)">
    <rect x="-12" y="12" width="225" height="167" rx="4" fill={`url(#${id}-glass)`} stroke="#ac95c8"/>
    <Sheet id={id} width={226} height={166}/>
    <rect x="8" y="8" width="210" height="150" rx="2" fill="none" stroke="#b69890"/>
    <text x="22" y="31" className="folio-imprint">WEHIRE  /  PEOPLE TEAM</text>
    <text x="21" y="63" className="folio-print-title">Offer letter</text>
    <path d="M22 81h168m-168 10h144m-144 10h117" stroke="#a7929e" strokeWidth="2.5" strokeLinecap="round"/>
    <path d="M21 143h96" stroke="#b9a8ad"/>
    <path className="folio-sign" d="M24 137q24-42 20-16t7 8q14-24 11-10t11 4q8-7 14-2t21-4" fill="none" stroke="#604573" strokeWidth="2.8" pathLength="1" strokeLinecap="round"/>
    <g transform="translate(181 127)"><g className="folio-seal">
      <path d="m-15 8-6 24 10-4 4 8 7-23m13-8 8 27-10-4-5 8-7-26" fill="#aa8056"/>
      <circle r="23" fill={`url(#${id}-brass)`} stroke="#b47e52"/><circle r="18" fill="none" stroke="#ab784f" strokeDasharray="1 2"/>
      <path d="m-10 0 6 7L11-9" stroke="#75513b" strokeWidth="3.5" strokeLinecap="round" strokeLinejoin="round" fill="none"/>
    </g></g>
  </g>;
}

const scenes = [Draft, Submission, Screening, Shortlist, Interview, Offer];

export function HiringJourney({ caption }: { caption: string }) {
  const id = useId();
  const [stage, setStage] = useState(0);
  const chapter = chapters[stage];
  const Scene = scenes[stage];
  return <aside className="folio-shell" aria-label="The WeHire hiring journey">
    <div className="folio-panel">
      <header className="folio-header">
        <Link href="/" aria-label="WeHire home"><Brand inverted caption={caption}/></Link>
      </header>
      <figure className="folio-stage">
        <svg viewBox="0 0 580 270" aria-hidden="true" className="folio-art">
          <Materials id={id}/>
          <ellipse cx="290" cy="208" rx="250" ry="51" fill={`url(#${id}-pool)`}/>
          <g stroke="#d6c3f5" fill="none" opacity=".23">
            <ellipse cx="290" cy="202" rx="212" ry="35"/>
            <ellipse cx="290" cy="202" rx="184" ry="27" strokeDasharray="1 6"/>
            <path d="M62 202h24m408 0h24m-228 28v13"/>
          </g>
          <g key={stage} className="folio-scene" onAnimationEnd={event => {
            if (event.target === event.currentTarget && event.animationName === "folio-scene") {
              setStage(current => (current + 1) % chapters.length);
            }
          }}><Scene id={id}/></g>
        </svg>
        <figcaption>
          <h1>{chapter.title} <em>{chapter.emphasis}</em></h1>
          <p>{chapter.copy}</p>
        </figcaption>
      </figure>
      <div className="folio-controls" role="group" aria-label="Hiring journey chapters">
        {chapters.map(({ label }, i) => <button type="button" className="folio-marker" title={label} aria-label={label} aria-current={stage===i?"step":undefined} key={label} onClick={()=>setStage(i)}><span/></button>)}
      </div>
    </div>
  </aside>;
}
