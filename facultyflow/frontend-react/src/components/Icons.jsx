function SvgBase({ size, className = "w-4 h-4 shrink-0", children, ...props }) {
  const sizeProps = size ? { width: size, height: size } : {};
  const ariaHidden = props["aria-label"] ? undefined : props["aria-hidden"] ?? "true";
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={size ? `shrink-0 ${className}` : className}
      aria-hidden={ariaHidden}
      {...sizeProps}
      {...props}
    >
      {children}
    </svg>
  );
}

export function IconSun(props) {
  return (
    <SvgBase {...props}>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2.5v2" />
      <path d="M12 19.5v2" />
      <path d="M4.93 4.93l1.41 1.41" />
      <path d="M17.66 17.66l1.41 1.41" />
      <path d="M2.5 12h2" />
      <path d="M19.5 12h2" />
      <path d="M4.93 19.07l1.41-1.41" />
      <path d="M17.66 6.34l1.41-1.41" />
    </SvgBase>
  );
}

export function IconMoon(props) {
  return (
    <SvgBase {...props}>
      <path d="M20.2 14.4A8.5 8.5 0 0 1 9.6 3.8a8.5 8.5 0 1 0 10.6 10.6Z" />
    </SvgBase>
  );
}

export function IconMonitor(props) {
  return (
    <SvgBase {...props}>
      <rect x="3" y="4" width="18" height="12" rx="2.5" />
      <path d="M8 20h8" />
      <path d="M12 16v4" />
    </SvgBase>
  );
}

export function IconDashboard(props) {
  return (
    <SvgBase {...props}>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.75" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.75" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.75" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.75" />
    </SvgBase>
  );
}

export function IconUsers(props) {
  return (
    <SvgBase {...props}>
      <path d="M16 20v-1.5a3.5 3.5 0 0 0-3.5-3.5h-5A3.5 3.5 0 0 0 4 18.5V20" />
      <circle cx="10" cy="7.5" r="3.25" />
      <path d="M20 20v-1.5a3.5 3.5 0 0 0-2.5-3.35" />
      <path d="M15.5 4.4a3.25 3.25 0 0 1 0 6.2" />
    </SvgBase>
  );
}

export function IconCheckCircle(props) {
  return (
    <SvgBase {...props}>
      <circle cx="12" cy="12" r="9" />
      <path d="M8.5 12.2l2.3 2.3 4.7-4.8" />
    </SvgBase>
  );
}

export function IconChartBar(props) {
  return (
    <SvgBase {...props}>
      <path d="M4 20h16" />
      <rect x="6" y="11" width="3" height="6" rx="1" />
      <rect x="10.5" y="6" width="3" height="11" rx="1" />
      <rect x="15" y="9" width="3" height="8" rx="1" />
    </SvgBase>
  );
}

export function IconAlertTriangle(props) {
  return (
    <SvgBase {...props}>
      <path d="M10.4 4.4L2.9 17.5A1.8 1.8 0 0 0 4.5 20h15a1.8 1.8 0 0 0 1.6-2.5L13.6 4.4a1.8 1.8 0 0 0-3.2 0Z" />
      <path d="M12 9.5v4" />
      <path d="M12 16.5h.01" />
    </SvgBase>
  );
}

export function IconFileText(props) {
  return (
    <SvgBase {...props}>
      <path d="M14 3.5H7a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8.5L14 3.5Z" />
      <path d="M14 3.5V8.5h5" />
      <path d="M9 13h6" />
      <path d="M9 16.5h4" />
    </SvgBase>
  );
}

export function IconFolderLock(props) {
  return (
    <SvgBase {...props}>
      <path d="M3.5 7.5a2 2 0 0 1 2-2h4.2l1.8 2h7a2 2 0 0 1 2 2V12" />
      <path d="M3.5 7.5v10a2 2 0 0 0 2 2h7" />
      <rect x="14.5" y="14.5" width="6.5" height="5" rx="1.2" />
      <path d="M16 14.5V13a1.75 1.75 0 0 1 3.5 0v1.5" />
    </SvgBase>
  );
}

export function IconDatabase(props) {
  return (
    <SvgBase {...props}>
      <ellipse cx="12" cy="6" rx="7.5" ry="2.75" />
      <path d="M4.5 6v6c0 1.52 3.36 2.75 7.5 2.75s7.5-1.23 7.5-2.75V6" />
      <path d="M4.5 12v6c0 1.52 3.36 2.75 7.5 2.75s7.5-1.23 7.5-2.75v-6" />
    </SvgBase>
  );
}

export function IconShield(props) {
  return (
    <SvgBase {...props}>
      <path d="M12 3.2L5 6.2v5.4c0 4.6 3 8.1 7 9.4 4-1.3 7-4.8 7-9.4V6.2l-7-3Z" />
      <path d="M9.5 12l1.8 1.8 3.5-3.6" />
    </SvgBase>
  );
}

export function IconGraduationCap(props) {
  return (
    <SvgBase {...props}>
      <path d="M2.5 9.5L12 5l9.5 4.5L12 14 2.5 9.5Z" />
      <path d="M6.5 11.5v4.8c0 1.5 2.5 2.7 5.5 2.7s5.5-1.2 5.5-2.7v-4.8" />
      <path d="M20 10.5v5" />
    </SvgBase>
  );
}

export function IconSearch(props) {
  return (
    <SvgBase {...props}>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M15.8 15.8L20 20" />
    </SvgBase>
  );
}

export function IconUpload(props) {
  return (
    <SvgBase {...props}>
      <path d="M12 15.5V4.5" />
      <path d="M7.5 9L12 4.5 16.5 9" />
      <path d="M4.5 16.5v2a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5v-2" />
    </SvgBase>
  );
}

export function IconDownload(props) {
  return (
    <SvgBase {...props}>
      <path d="M12 4.5v11" />
      <path d="M7.5 11.5L12 16l4.5-4.5" />
      <path d="M4.5 16.5v2a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5v-2" />
    </SvgBase>
  );
}

export function IconEye(props) {
  return (
    <SvgBase {...props}>
      <path d="M2.5 12s3.6-6 9.5-6 9.5 6 9.5 6-3.6 6-9.5 6-9.5-6-9.5-6Z" />
      <circle cx="12" cy="12" r="2.75" />
    </SvgBase>
  );
}

export function IconTrash(props) {
  return (
    <SvgBase {...props}>
      <path d="M4.5 6.5h15" />
      <path d="M9.5 4h5" />
      <path d="M6.5 6.5l.8 12a1.8 1.8 0 0 0 1.8 1.5h5.8a1.8 1.8 0 0 0 1.8-1.5l.8-12" />
      <path d="M10 10.5v5.5" />
      <path d="M14 10.5v5.5" />
    </SvgBase>
  );
}

export function IconRefresh(props) {
  return (
    <SvgBase {...props}>
      <path d="M19.5 11a7.5 7.5 0 0 0-13.2-4.6L4.5 8.5" />
      <path d="M4.5 4.5v4h4" />
      <path d="M4.5 13a7.5 7.5 0 0 0 13.2 4.6l1.8-2.1" />
      <path d="M19.5 19.5v-4h-4" />
    </SvgBase>
  );
}

export function IconChevronLeft(props) {
  return (
    <SvgBase {...props}>
      <path d="M14.5 6.5L9 12l5.5 5.5" />
    </SvgBase>
  );
}

export function IconChevronRight(props) {
  return (
    <SvgBase {...props}>
      <path d="M9.5 6.5L15 12l-5.5 5.5" />
    </SvgBase>
  );
}

export function IconX(props) {
  return (
    <SvgBase {...props}>
      <path d="M6.5 6.5l11 11" />
      <path d="M17.5 6.5l-11 11" />
    </SvgBase>
  );
}

export function IconCheck(props) {
  return (
    <SvgBase {...props}>
      <path d="M5.5 12.5l4.2 4.2 8.8-9" />
    </SvgBase>
  );
}

export function IconSparkles(props) {
  return (
    <SvgBase {...props}>
      <path d="M12 3.5l1.6 4.4 4.4 1.6-4.4 1.6L12 15.5l-1.6-4.4L6 9.5l4.4-1.6L12 3.5Z" />
      <path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2Z" />
    </SvgBase>
  );
}

export function IconMic(props) {
  return (
    <SvgBase {...props}>
      <rect x="9.25" y="3.5" width="5.5" height="10" rx="2.75" />
      <path d="M6.5 11.5a5.5 5.5 0 0 0 11 0" />
      <path d="M12 17v3.5" />
      <path d="M9 20.5h6" />
    </SvgBase>
  );
}

export function IconPlus(props) {
  return (
    <SvgBase {...props}>
      <path d="M12 5v14" />
      <path d="M5 12h14" />
    </SvgBase>
  );
}

export function IconLock(props) {
  return (
    <SvgBase {...props}>
      <rect x="5" y="10.5" width="14" height="9.5" rx="2" />
      <path d="M8.5 10.5V7.5a3.5 3.5 0 0 1 7 0v3" />
    </SvgBase>
  );
}

export function IconArrowUpDown(props) {
  return (
    <SvgBase {...props}>
      <path d="M8 5v14" />
      <path d="M4.5 8.5L8 5l3.5 3.5" />
      <path d="M16 19V5" />
      <path d="M12.5 15.5L16 19l3.5-3.5" />
    </SvgBase>
  );
}

export function IconUser(props) {
  return (
    <SvgBase {...props}>
      <circle cx="12" cy="8" r="3.5" />
      <path d="M5.5 19.5a6.5 6.5 0 0 1 13 0" />
    </SvgBase>
  );
}

export function IconLogOut(props) {
  return (
    <SvgBase {...props}>
      <path d="M10 4.5H6a1.5 1.5 0 0 0-1.5 1.5v12A1.5 1.5 0 0 0 6 19.5h4" />
      <path d="M15 8l4 4-4 4" />
      <path d="M9.5 12H19" />
    </SvgBase>
  );
}

export function IconCalendar(props) {
  return (
    <SvgBase {...props}>
      <rect x="3.5" y="5" width="17" height="15" rx="2.2" />
      <path d="M8 3.5v3" />
      <path d="M16 3.5v3" />
      <path d="M3.5 9.5h17" />
    </SvgBase>
  );
}

export function IconClock(props) {
  return (
    <SvgBase {...props}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5v4.5l3 2" />
    </SvgBase>
  );
}

export function IconSend(props) {
  return (
    <SvgBase {...props}>
      <path d="M20.5 4.5L10 15" />
      <path d="M20.5 4.5L14 20.5l-4-5.5-5.5-4L20.5 4.5Z" />
    </SvgBase>
  );
}

export function IconKey(props) {
  return (
    <SvgBase {...props}>
      <circle cx="8.5" cy="14" r="3.75" />
      <path d="M11.3 11.4L19 4" />
      <path d="M16.5 6.5L19 9" />
      <path d="M14.5 8.5L16.5 10.5" />
    </SvgBase>
  );
}

export function IconPrinter(props) {
  return (
    <SvgBase {...props}>
      <path d="M6.5 9V4.5h11V9" />
      <rect x="4" y="9" width="16" height="7" rx="2" />
      <path d="M7.5 13.5h9v6h-9z" />
    </SvgBase>
  );
}
