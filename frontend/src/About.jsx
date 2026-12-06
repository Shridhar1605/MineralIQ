import React from 'react';
import { team } from './team';
function Person({ person }) {
  const initials = person.name.split(/\s+/).map(s => s[0]).slice(0, 2).join('').toUpperCase();
  return <article className="team-person">{person.portrait ? <img src={person.portrait} alt="" /> : <span className="team-avatar" aria-hidden="true">{initials}</span>}<div><h3>{person.name}</h3>{person.role && <p>{person.role}</p>}{person.url && <a href={person.url} target="_blank" rel="noreferrer">View profile ↗</a>}</div></article>;
}
export default function About() {
  return <><div className="page-head"><div><p className="eyebrow">THE PEOPLE BEHIND MINERALIQ</p><h1>About the team</h1><p className="lede">A research workspace built to make critical-mineral evidence easier to explore.</p></div></div>
    <section className="card about-intro"><div><p className="eyebrow">OUR PROJECT</p><h2>Connecting research with evidence.</h2><p>MineralIQ brings Indian patent publications and research records together to help explore activity across the critical minerals value chain. It was developed for a hackathon submission.</p><p>Results are exploratory and should be reviewed against their original sources.</p></div><div className="about-minerals" aria-label="Five pilot minerals"><span>Li</span><span>REE</span><span>C</span><span>Co</span><span>Ni</span></div></section>
    {(team.teamName || team.campus || team.members.length > 0 || team.mentor) && <section className="card"><h2>{team.teamName || 'Our team'}</h2>{team.campus && <p>{team.campus}</p>}<div className="team-grid">{team.members.filter(p => p.name).map(p => <Person key={p.name} person={p} />)}</div>{team.mentor?.name && <><h2>Mentor</h2><Person person={team.mentor} /></>}</section>}
  </>;
}
