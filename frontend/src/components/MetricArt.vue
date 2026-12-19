<script setup>
defineProps({ kind: String })
</script>
<template>
  <svg class="metric-art" aria-hidden="true" viewBox="0 0 88 76" width="78">
    <defs>
      <linearGradient :id="kind + 'front'" x1="0" y1="0" x2=".82" y2=".9">
        <stop stop-color="currentColor" stop-opacity=".42" />
        <stop offset="1" stop-color="currentColor" />
      </linearGradient>
      <linearGradient :id="kind + 'cyl'">
        <stop stop-color="currentColor" stop-opacity=".92" />
        <stop offset=".31" stop-color="currentColor" stop-opacity=".52" />
        <stop offset="1" stop-color="currentColor" />
      </linearGradient>
    </defs>
    <ellipse cx="45" cy="65" rx="29" ry="5" fill="currentColor" opacity=".095" />
    <g v-if="kind === 'projects'" transform="rotate(-9 44 42)">
      <path d="M13 55V20q0-6 6-6h16l7 8h23q6 0 6 6v29q0 6-6 6H19q-6 0-6-8" fill="currentColor" />
      <rect x="20" y="24" width="45" height="32" rx="3" fill="#fff" transform="rotate(-5 40 40)" />
      <path d="M14 58l5-25q1-4 6-4h50q5 0 4 5l-6 25q-1 5-7 5H19q-6 0-5-6" fill="#fff" />
      <path
        d="M14 58l5-25q1-4 6-4h50q5 0 4 5l-6 25q-1 5-7 5H19q-6 0-5-6"
        fill="url(#projectsfront)"
        stroke="#ffffff88"
      />
      <path d="M55 52h10" stroke="#fff" stroke-width="3" stroke-linecap="round" />
    </g>
    <g v-else-if="kind === 'datasets'">
      <g v-for="n in [2, 1, 0]" :key="n" :transform="'translate(0 ' + n * 16 + ')'">
        <path d="M20 18v10a24 8.5 0 0 0 48 0V18Z" fill="url(#datasetscyl)" />
        <ellipse cx="44" cy="18" rx="24" ry="8.5" fill="white" />
        <ellipse cx="44" cy="18" rx="24" ry="8.5" fill="currentColor" opacity=".36" />
        <circle cx="59" cy="28" r="1.65" fill="white" />
      </g>
    </g>
    <g v-else-if="kind === 'versions'">
      <g v-for="n in [2, 1, 0]" :key="n" :transform="'translate(0 ' + n * 13 + ')'">
        <path d="M16 21Q13 23 16 26L41 40Q44 42 47 40L72 26Q75 23 72 21L47 8Q44 6 41 8Z" fill="#fff" />
        <path
          d="M16 21Q13 23 16 26L41 40Q44 42 47 40L72 26Q75 23 72 21L47 8Q44 6 41 8Z"
          fill="url(#versionsfront)"
          :opacity="1 - n * 0.16"
          stroke="white"
          stroke-width="1.1"
        />
      </g>
      <path d="M32 23l12 6 12-6-12-6Z" fill="#ffffff99" />
    </g>
    <g v-else>
      <path d="M35 14h18V30L71 56Q76 66 65 66H23Q12 66 17 56L35 30Z" fill="currentColor" opacity=".29" />
      <path d="M31 13H57" stroke="currentColor" stroke-width="7" stroke-linecap="round" opacity=".73" />
      <path d="M30 43Q37 39 44 43T58 43L67 57Q70 63 62 63H26Q18 63 21 57Z" fill="url(#experimentsfront)" />
      <path
        d="M39 19V31L25 53"
        stroke="#fff"
        opacity=".88"
        stroke-width="3"
        stroke-linecap="round"
        fill="none"
      />
      <circle cx="42" cy="53" r="3" fill="#fffbdf" />
      <circle cx="52" cy="49" r="2" fill="#fffbdf" />
      <circle cx="43" cy="35" r="3.8" fill="currentColor" opacity=".74" />
      <circle cx="48" cy="24" r="2" fill="currentColor" />
    </g>
  </svg>
</template>
