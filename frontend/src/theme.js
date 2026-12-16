import { alpha, createTheme } from "@mui/material/styles";

// Chart palette (dataviz reference instance): fixed categorical order; dark steps are selected, not flipped.
export const SERIES = {
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
};
// Chart surfaces = card colours, so bar gaps and marker rings match the card behind them.
export const SURFACE = { light: "#ffffff", dark: "#151923" };
export const TEXT = { light: { primary: "#0f172a", secondary: "#64748b" }, dark: { primary: "#e8ecf3", secondary: "#94a3b8" } };

// Brand
export const BRAND = {
  gradient: "linear-gradient(135deg, #6366f1 0%, #8b5cf6 55%, #ec4899 100%)",
  sidebar: "linear-gradient(180deg, #0b1020 0%, #111833 100%)",
};

const FONT = '"Inter Variable", Inter, "Segoe UI Variable", "Segoe UI", system-ui, -apple-system, Roboto, sans-serif';

export function makeTheme(mode) {
  const light = mode === "light";
  const primary = light ? "#4f46e5" : "#818cf8";
  const border = light ? "#e7eaf1" : "#232a38";
  const bg = light ? "#f5f6fb" : "#0c0f16";
  return createTheme({
    palette: {
      mode,
      primary: { main: primary, contrastText: "#ffffff" },
      secondary: { main: light ? "#db2777" : "#f472b6" },
      success: { main: light ? "#059669" : "#34d399" },
      warning: { main: light ? "#d97706" : "#fbbf24" },
      error: { main: light ? "#dc2626" : "#f87171" },
      info: { main: light ? "#0284c7" : "#38bdf8" },
      background: { default: bg, paper: SURFACE[mode] },
      text: TEXT[mode],
      divider: border,
    },
    shape: { borderRadius: 12 },
    typography: {
      fontFamily: FONT,
      h4: { fontWeight: 700, letterSpacing: "-0.025em" },
      h5: { fontWeight: 700, letterSpacing: "-0.02em" },
      h6: { fontWeight: 650, letterSpacing: "-0.01em" },
      subtitle1: { fontWeight: 600 },
      subtitle2: { fontWeight: 600 },
      button: { fontWeight: 600, textTransform: "none", letterSpacing: 0 },
      overline: { fontWeight: 700, letterSpacing: "0.08em" },
    },
    components: {
      MuiCssBaseline: {
        styleOverrides: {
          body: { fontFeatureSettings: '"cv11", "ss01"', WebkitFontSmoothing: "antialiased" },
          "*::-webkit-scrollbar": { width: 10, height: 10 },
          "*::-webkit-scrollbar-thumb": { background: light ? "#cbd2e0" : "#2d3546", borderRadius: 8, border: `2px solid ${bg}` },
          "*::-webkit-scrollbar-track": { background: "transparent" },
        },
      },
      MuiPaper: {
        defaultProps: { elevation: 0 },
        styleOverrides: {
          root: { backgroundImage: "none" },
          outlined: { borderColor: border },
          rounded: { borderRadius: 16 },
        },
        variants: [{
          props: { variant: "elevation" },
          style: {
            border: `1px solid ${border}`,
            boxShadow: light ? "0 1px 2px rgba(15,23,42,.04), 0 4px 16px rgba(15,23,42,.04)" : "0 1px 2px rgba(0,0,0,.3)",
          },
        }],
      },
      MuiCard: { styleOverrides: { root: { borderRadius: 16, transition: "box-shadow .2s, transform .2s, border-color .2s" } } },
      MuiCardActionArea: { styleOverrides: { root: { borderRadius: 16 } } },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: {
          root: { borderRadius: 10, paddingInline: 16 },
          containedPrimary: { background: `linear-gradient(135deg, ${primary}, ${light ? "#7c3aed" : "#a78bfa"})`,
            "&:hover": { filter: "brightness(1.07)" },
            "&.Mui-disabled": { background: light ? "#e5e7f0" : "#262c3a", color: light ? "#9aa1b4" : "#5d6578" } },
          outlined: { borderColor: border },
        },
      },
      MuiIconButton: { styleOverrides: { root: { borderRadius: 10 } } },
      MuiChip: { styleOverrides: { root: { borderRadius: 8, fontWeight: 500 }, outlined: { borderColor: border } } },
      MuiOutlinedInput: {
        styleOverrides: {
          root: { borderRadius: 10, backgroundColor: light ? "#ffffff" : "#10141d",
            "& .MuiOutlinedInput-notchedOutline": { borderColor: border } },
        },
      },
      MuiTableContainer: { styleOverrides: { root: { borderRadius: 12 } } },
      MuiTableCell: {
        styleOverrides: {
          root: { borderColor: border, paddingTop: 11, paddingBottom: 11 },
          sizeSmall: { paddingTop: 9, paddingBottom: 9 },
          head: { fontWeight: 700, fontSize: 11.5, textTransform: "uppercase", letterSpacing: "0.06em", whiteSpace: "nowrap",
            color: TEXT[mode].secondary, backgroundColor: light ? "#f7f8fc" : "#121620", borderBottomWidth: 1 },
        },
      },
      MuiTablePagination: { styleOverrides: { root: { borderTop: `1px solid ${border}` }, toolbar: { minHeight: 52 } } },
      MuiTableRow: { styleOverrides: { root: { "&:last-child td": { borderBottom: 0 }, "&.MuiTableRow-hover:hover": { backgroundColor: alpha(primary, light ? 0.04 : 0.08) } } } },
      MuiToggleButtonGroup: { styleOverrides: { root: { borderRadius: 10, backgroundColor: light ? "#f1f3f9" : "#10141d", padding: 3, gap: 3 },
        grouped: { border: "0 !important", borderRadius: "8px !important" } } },
      MuiToggleButton: {
        styleOverrides: {
          root: { textTransform: "none", fontWeight: 600, color: TEXT[mode].secondary,
            "&.Mui-selected": { backgroundColor: SURFACE[mode], color: primary,
              boxShadow: light ? "0 1px 3px rgba(15,23,42,.12)" : "0 1px 3px rgba(0,0,0,.5)" } },
        },
      },
      MuiTabs: { styleOverrides: { indicator: { height: 3, borderRadius: 3 } } },
      MuiTab: { styleOverrides: { root: { textTransform: "none", fontWeight: 600, minHeight: 44 } } },
      MuiAlert: { styleOverrides: { root: { borderRadius: 12, alignItems: "center" } } },
      MuiDialog: { styleOverrides: { paper: { borderRadius: 20 } } },
      MuiDrawer: { styleOverrides: { paper: { borderRight: "none" } } },
      MuiLinearProgress: { styleOverrides: { root: { borderRadius: 8, height: 6 }, bar: { borderRadius: 8 } } },
      MuiTooltip: { styleOverrides: { tooltip: { borderRadius: 8, fontSize: 12, fontWeight: 500 } } },
      MuiAccordion: { styleOverrides: { root: { "&:before": { display: "none" } } } },
      MuiMenu: { styleOverrides: { paper: { borderRadius: 12, border: `1px solid ${border}` } } },
    },
  });
}
