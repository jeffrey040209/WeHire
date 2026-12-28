"use client";

import Link from "next/link";
import { useState } from "react";
import { Brand } from "./brand";
import "./hiring-journey.css";

const chapters = [
  { id: "draft", label: "Draft a vacancy", title: "Define the", emphasis: "role.", copy: "A hiring manager drafts a Data Analyst posting for JobStreet, starting with the work the new hire will own." },
  { id: "apply", label: "Submit an application", title: "Send the", emphasis: "application.", copy: "The candidate attaches their resume and clicks Apply on JobStreet." },
  { id: "scan", label: "Screen a resume", title: "Read the", emphasis: "evidence.", copy: "In WeHire, the team reviews experience and projects against the vacancy scorecard." },
  { id: "shortlist", label: "Build the shortlist", title: "Choose who", emphasis: "to meet.", copy: "The recruiter reviews the evidence and adds a candidate to the interview shortlist." },
  { id: "interview", label: "Meet the candidate", title: "Start the", emphasis: "conversation.", copy: "The team meets the candidate on Google Meet to talk through the work behind the resume." },
  { id: "offer", label: "Sign the offer", title: "Sign the", emphasis: "offer.", copy: "The offer arrives in Gmail. The candidate opens the attached letter, reviews the terms and signs." },
] as const;

type Scene = typeof chapters[number]["id"];
const assets = "/hiring-journey";

// The drawings use the photographs' native 3:2 coordinate system. The camera
// crops the photograph and these marks together at every viewport size.
function SurfaceAction({ scene }: { scene: Scene }) {
  if (scene === "draft") {
    return <svg className="folio-surface" viewBox="0 0 600 400">
      <g transform="matrix(1 .13 -.16 1 302 225)" fill="#363432">
        <svg width="98" height="9" y="-5" overflow="hidden">
          <text className="folio-type" x="0" y="5" fontSize="4.1" fontFamily="Arial, sans-serif">Build dashboards for the operations team.</text>
        </svg>
        <path className="folio-caret" d="M0 -4v5" stroke="currentColor" strokeWidth=".6"/>
      </g>
    </svg>;
  }
  if (scene === "apply") {
    return <svg className="folio-surface" viewBox="0 0 600 400">
      <g transform="matrix(1 .19 -.28 1 506 263)">
        <g className="folio-applied">
          <rect width="31" height="15" rx="3" fill="#284a36"/>
          <path d="m4 7 2 2 4-5" fill="none" stroke="#fff" strokeWidth="1"/>
          <text x="12" y="9.8" fontFamily="Arial, sans-serif" fontSize="4.2" fill="white">Applied</text>
        </g>
        <g className="folio-cursor">
          <path d="M0 0 1.7 9.2l2-2.6 2.1 3.5 1.7-1-2-3.5 3.1-.3Z" fill="#18151a" stroke="#fff" strokeWidth=".8"/>
        </g>
      </g>
    </svg>;
  }
  if (scene === "scan") {
    return <svg className="folio-surface" viewBox="0 0 600 400">
      <path className="folio-evidence" d="M199 139h193m-193 5h105M198 185h86" stroke="#ddad49" strokeOpacity=".46" strokeWidth="4" />
      <g className="folio-scan"><path d="M166 70h268" stroke="#29947e" strokeWidth="1.2"/><path d="M166 67h268" stroke="#6ac6ac" strokeOpacity=".28" strokeWidth="5"/></g>
    </svg>;
  }
  return null;
}

export function HiringJourney({ caption }: { caption: string }) {
  const [stage, setStage] = useState(0);
  const chapter = chapters[stage];

  return <aside className="folio-shell" aria-label="The WeHire hiring journey">
    <div className="folio-panel" data-scene={chapter.id}>
      <header className="folio-header"><Link href="/" aria-label="WeHire home"><Brand inverted caption={caption} /></Link></header>
      <figure className="folio-stage">
        <div className="folio-frame">
          <div key={chapter.id} className="folio-scene" aria-hidden="true" onAnimationEnd={event => {
            if (event.target === event.currentTarget && event.animationName === "folio-scene")
              setStage(current => (current + 1) % chapters.length);
          }}>
            <div className="folio-photo" style={{ backgroundImage: `url(${assets}/${chapter.id}.webp)` }} />
            {(chapter.id === "interview" || chapter.id === "shortlist" || chapter.id === "offer") && <video className="folio-film" autoPlay muted playsInline preload="none" poster={`${assets}/${chapter.id}.webp`}>
              <source media="(min-width: 64rem) and (prefers-reduced-motion: no-preference)" src={`${assets}/${chapter.id}.mp4`} type="video/mp4" />
            </video>}
            <SurfaceAction scene={chapter.id} />
          </div>
        </div>
        <figcaption><h1>{chapter.title} <em>{chapter.emphasis}</em></h1><p>{chapter.copy}</p></figcaption>
      </figure>
      <div className="folio-controls" role="group" aria-label="Hiring journey chapters">
        {chapters.map(({ label, id }, i) =>
          <button type="button" className="folio-marker" title={label} aria-label={label} aria-current={stage === i ? "step" : undefined} key={id} onClick={() => setStage(i)}><span /></button>
        )}
      </div>
    </div>
  </aside>;
}
