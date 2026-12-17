import { Component } from "react";
import { Alert, Box, Button, Stack, Typography } from "@mui/material";

/** Keeps one broken page from blanking the whole app; offers a retry. Resets when `resetKey` (the route) changes. */
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error("UI error", error, info?.componentStack); // eslint-disable-line no-console
  }

  componentDidUpdate(prev) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }

  render() {
    if (!this.state.error) return this.props.children;
    const chunk = /Loading chunk|dynamically imported module|Importing a module script failed/i.test(String(this.state.error?.message));
    return (
      <Box sx={{ p: 3, maxWidth: 720 }}>
        <Alert severity="error">
          <Typography fontWeight={700}>{chunk ? "The application was updated" : "This page could not be displayed"}</Typography>
          <Typography variant="body2" sx={{ mt: 0.5 }}>
            {chunk ? "Reload to get the new version." : "Your data is safe. Try again, or reload the page if the problem persists."}
          </Typography>
          <Stack direction="row" spacing={1} sx={{ mt: 1.5 }}>
            {!chunk && <Button size="small" variant="outlined" onClick={() => this.setState({ error: null })}>Try again</Button>}
            <Button size="small" variant="contained" onClick={() => window.location.reload()}>Reload</Button>
          </Stack>
        </Alert>
      </Box>
    );
  }
}
