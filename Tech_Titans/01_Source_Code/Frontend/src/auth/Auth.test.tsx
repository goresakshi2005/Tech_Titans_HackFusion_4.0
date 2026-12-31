import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { isValidEmail } from "./authApi";
import Login from "./Login";
import Register from "./Register";
import VerifyEmail from "./VerifyEmail";
import WelcomePage from "./WelcomePage";

describe("authentication pages", () => {
  it("validates email addresses cleanly", () => {
    expect(isValidEmail("citizen@example.com")).toBe(true);
    expect(isValidEmail("  user@domain.org  ")).toBe(true);
    expect(isValidEmail("bad-email")).toBe(false);
    expect(isValidEmail("user@domain")).toBe(false);
  });

  it("renders WelcomePage links to register and login", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter initialEntries={["/welcome"]}>
        <WelcomePage />
      </MemoryRouter>,
    );
    expect(html).toContain("/register");
    expect(html).toContain("/login");
    expect(html).toContain("/officer");
    // An account is needed: there is no way on without one.
    expect(html).not.toContain("continue-guest");
  });

  it("renders Register form fields including consent", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter initialEntries={["/register"]}>
        <Register />
      </MemoryRouter>,
    );
    expect(html).toContain("Create your account");
    expect(html).toContain("register-name");
    expect(html).toContain("register-profession");
    expect(html).toContain("Student");
    expect(html).toContain("Farmer");
    expect(html).toContain("Teacher");
    expect(html).toContain("register-gender");
    expect(html).toContain("register-email");
    expect(html).toContain("register-password");
    expect(html).toContain("register-confirm-password");
    // The email code step is off until a mail server is set up, so the button promises no code.
    expect(html).toContain("Create an account");
    expect(html).not.toContain("send code");
  });

  it("renders Login form fields", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter initialEntries={["/login"]}>
        <Login />
      </MemoryRouter>,
    );
    expect(html).toContain("Sign in");
    expect(html).toContain("login-email");
    expect(html).toContain("login-password");
  });

  it("renders VerifyEmail with 6 OTP inputs and demo code when provided", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter
        initialEntries={[
          {
            pathname: "/verify",
            search: "?email=asha%40example.com",
            state: { email: "asha@example.com", delivery: "simulated", demoCode: "123456" },
          },
        ]}
      >
        <VerifyEmail />
      </MemoryRouter>,
    );
    expect(html).toContain("Verify your email");
    expect(html).toContain("otp-0");
    expect(html).toContain("otp-5");
    expect(html).toContain("123456");
    expect(html).toContain("asha@example.com");
  });
});
