<template>
  <svg viewBox="0 0 245 132" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="rdg-wall"><stop stop-color="#52c3a9"/><stop offset=".55" stop-color="#119481"/><stop offset="1" stop-color="#087362"/></linearGradient>
      <linearGradient id="rdg-lid" x2=".7" y2="1"><stop stop-color="#bbf3de"/><stop offset="1" stop-color="#48beab"/></linearGradient>
      <pattern id="rdg-dot" width="12" height="12" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".9" fill="#36937d" opacity=".28"/></pattern>
      <g id="rdg-layer">
        <path d="M-38 0v16a38 15 0 0 0 76 0V0" fill="url(#rdg-wall)" stroke="#128b78"/>
        <ellipse rx="38" ry="15" fill="url(#rdg-lid)" stroke="#128b78"/>
        <path d="M-36 2a37 15 0 0 0 72 0" stroke="#d8fff0" opacity=".86"/>
        <circle cx="23" cy="18" r="1.9" fill="#bffce2"/><circle cx="29" cy="15" r="1.9" fill="#bffce2"/>
      </g>
      <g id="rdg-sheet" stroke="#2e9b86" stroke-width="1.2" stroke-linejoin="round">
        <rect x="0" y="0" width="49" height="43" rx="5" fill="#f6fffb"/>
        <path d="M0 12V5a5 5 0 0 1 5-5h39a5 5 0 0 1 5 5v7Z" fill="#80d3b9"/>
        <path d="M10 12v31M1 22h47M1 32h47" opacity=".45"/><path d="M16 17h21M16 27h14M16 37h23"/>
        <circle cx="6" cy="6" r="1.3" fill="#fff" stroke="none"/>
      </g>
    </defs>
    <path fill="url(#rdg-dot)" d="M20 0h225v132H20z"/>
    <path d="M22 80l87 49 115-65M33 55l121 68 84-47M85 20l138 79M73 117L228 31" stroke="#74c8b2" opacity=".28"/>
    <path d="m44 60 79 45 86-48M144 86l26 15 44-24" stroke="#159884" stroke-dasharray="4 3" stroke-width="1.5"/>
    <ellipse cx="129" cy="101" rx="45" ry="17" fill="#0d886a" opacity=".12"/>
    <g transform="translate(129 84)"><use href="#rdg-layer"/><use href="#rdg-layer" y="-21"/><use href="#rdg-layer" y="-42"/>
      <ellipse cy="-42" rx="27" ry="9.5" stroke="#d0f8e8" stroke-width="1.5"/></g>
    <use href="#rdg-sheet" transform="matrix(.8 .44 0 .95 43 32)"/>
    <use href="#rdg-sheet" transform="matrix(.92 -.51 0 1.02 157 72)"/>
    <g fill="#36b396"><circle cx="56" cy="99" r="3"/><circle cx="194" cy="24" r="3"/><path d="m80 18 5-3 5 3-5 3zM217 95l5-3 5 3-5 3z"/></g>
  </svg>
</template>
