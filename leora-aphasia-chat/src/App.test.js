import { render, screen } from "@testing-library/react";
import App from "./App";

// With no saved profile, the app opens on calibration.
test("shows calibration for a new user", () => {
  render(<App />);
  expect(screen.getByText(/let's learn how you talk/i)).toBeInTheDocument();
  expect(screen.getByPlaceholderText(/your first name/i)).toBeInTheDocument();
});
