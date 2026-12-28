<script setup>
defineProps({ name: String, size: { type: Number, default: 20 } })
const shapes = {
  dashboard: 'M3 3h7v8H3z M14 3h7v5h-7z M3 15h7v6H3z M14 12h7v9h-7z',
  projects: 'M3 8V6a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8h18',
  datasets: 'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0v12a8 3 0 0 0 16 0V6 M4 12a8 3 0 0 0 16 0',
  quality: 'm12 2 8 3v6q0 7-8 11-8-4-8-11V5z M8.5 11.5l2.5 2.5 5-5',
  versions: 'm2 7 10-5 10 5-10 5z M2 12l10 5 10-5 M2 17l10 5 10-5',
  experiments: 'M8 3h8 M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3 M8 13h8',
  reviews: 'M9 5H5v16h14V5h-4M9 3h6v4H9zM8 13l3 3 5-6',
  lineage: 'M9 3h6v5H9z M3 16h6v5H3z M15 16h6v5h-6z M12 8v4 M6 16v-4h12v4',
  ai: 'M10 4Q11 13 19 14Q11 15 10 22Q9 15 2 14Q9 13 10 4Z M18 2Q18 6 22 6Q18 6 18 10Q18 6 14 6Q18 6 18 2Z',
  system:
    'm10 3 4 0 .8 2.3 2.1 1.2 2.5-.4 2 3.6-1.7 1.9v1.8l1.6 1.9-2 3.4-2.5-.4-2 1.1-.8 2.2h-4L9.2 19.4l-2-1.1-2.5.4-2-3.4 1.6-1.9v-1.8L2.6 9.7l2-3.6 2.5.4 2.1-1.2z M15.3 12.3a3.3 3.3 0 1 1-6.6 0 3.3 3.3 0 1 1 6.6 0',
  platform:
    'M4 5h16v5H4z M4 14h7v5H4z M15 14h5v5h-5z',
  lab: 'M9 3h6M10 3v5.2L4.6 18.4q-.9 1.6 1 1.6h12.8q1.9 0 1-1.6L14 8.2V3M8.2 14h7.6',
  panel: 'M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2 M9 4v16',
  search: 'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0 M16 16l5 5',
  audit: 'M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v5l3 2',
  next: 'm9 6 6 6-6 6',
  down: 'm6 9 6 6 6-6',
  arrow: 'M3 12h18m-7-7 7 7-7 7',
  plus: 'M5 12h14M12 5v14',
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  list: 'M4 5h1m4 0h11M4 12h1m4 0h11M4 19h1m4 0h11',
  date: 'M3 5h18v16H3z M3 10h18 M7 3v4m10-4v4',
  star: 'm12 2 3.1 6.5 7 1-5.1 5 1.2 7-6.2-3.4-6.2 3.4 1.2-7-5.1-5 7-1Z',
  close: 'M5 5l14 14 M5 19 19 5',
  car: 'M3 11l2-5q.4-1 2-1h10q1.5 0 2 1l2 5v8h-3v-2H6v2H3z M3 11h18M6 14h2m8 0h2M2 9h2m16 0h2',
  user: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21a8 7 0 0 1 16 0',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 3q-1 .5-1 2m0 3h.01',
  upload: 'M4 15v5h16v-5M12 15V3m-5 5 5-5 5 5',
  refresh: 'M3 11a9 9 0 0 1 16-5l2 3m0-6v6h-6M21 13a9 9 0 0 1-16 5l-2-3m0 6v-6h6',
  check: 'M5 13l4 4L19 7',
}
</script>
<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.75"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path :d="shapes[name]" />
  </svg>
</template>
