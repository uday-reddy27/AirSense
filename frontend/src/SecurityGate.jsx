
import React, {
  createContext,
  useContext,
  useEffect,
  useState
} from "react";

import {
  Wind,
  ShieldCheck,
  LockKeyhole,
  LogOut,
  Activity,
  AlertCircle,
  RefreshCw
} from "lucide-react";


// ==================================================
// 1. AUTHENTICATION CONTEXT
// ==================================================

const SessionContext = createContext(null);

const API = `${import.meta.env.VITE_API_BASE || ""}/api`;


// ==================================================
// 2. SAME-ORIGIN API CLIENT
// ==================================================

async function request(path, options = {}) {

  const response = await fetch(

    `${API}${path}`,

    {

      cache: "no-store",

      credentials: "same-origin",

      ...options
    }
  );

  let data;

  try {

    data = await response.json();

  } catch {

    throw new Error(

      "The backend did not return JSON."
    );
  }

  if (!response.ok) {

    const error = new Error(

      typeof data.detail === "string"

        ? data.detail

        : `Request failed (HTTP ${response.status})`
    );

    error.status = response.status;

    throw error;
  }

  return data;
}


// ==================================================
// 3. SECURITY PAGE LAYOUT
// ==================================================

function SecurityLayout({ children }) {

  return (

    <div
      style={{
        minHeight: "100vh",
        display: "grid",
        placeItems: "center",
        padding: 24,
        background:
          "radial-gradient(circle at top left, #dbeee7, #f4f8f6 55%, #e6eeeb)",
        color: "#192d37"
      }}
    >

      <section
        className="panel"
        style={{
          width: "100%",
          maxWidth: 440,
          padding: 32,
          borderRadius: 18,
          boxShadow:
            "0 16px 60px rgba(25,45,55,.09)"
        }}
      >

        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 12,
            marginBottom: 32
          }}
        >

          <div
            style={{
              display: "grid",
              placeItems: "center",
              width: 52,
              height: 52,
              borderRadius: 14,
              background: "#39877c",
              color: "white"
            }}
          >
            <Wind size={29} />
          </div>

          <div>

            <strong
              style={{
                fontSize: 25,
                fontWeight: 750
              }}
            >
              AirSense
            </strong>

            <div
              style={{
                fontSize: 10,
                color: "#64847e",
                letterSpacing: 1.8
              }}
            >
              AIR INTELLIGENCE
            </div>

          </div>

        </div>

        {children}

      </section>

    </div>
  );
}


// ==================================================
// 4. LOGIN SCREEN
// ==================================================

function LoginScreen({ onSuccess }) {

  const [password, setPassword] =
    useState("");

  const [busy, setBusy] =
    useState(false);

  const [error, setError] =
    useState("");


  async function submit(event) {

    event.preventDefault();

    if (busy) return;

    setBusy(true);

    setError("");

    try {

      const result = await request(

        "/auth/login",

        {

          method: "POST",

          headers: {

            "Content-Type": "application/json"
          },

          body: JSON.stringify({
            password
          })
        }
      );

      if (!result.authenticated) {

        throw new Error(
          "Authentication failed."
        );
      }

      onSuccess();

    } catch (err) {

      setError(err.message);

    } finally {

      setPassword("");

      setBusy(false);
    }
  }


  return (

    <SecurityLayout>

      <ShieldCheck
        size={34}
        color="#39877c"
      />

      <h1
        style={{
          fontSize: 27,
          fontWeight: 750,
          margin: "14px 0 8px"
        }}
      >
        Welcome to AirSense
      </h1>

      <p
        style={{
          color: "#647c82",
          fontSize: 14,
          marginBottom: 24
        }}
      >
        Sign in to your secure environmental
        intelligence workspace.
      </p>

      {error && (

        <div
          className="error"
          role="alert"
        >

          <AlertCircle size={18} />

          {error}

        </div>
      )}

      <form onSubmit={submit}>

        <label className="field">

          Operator password

          <input
            type="password"
            value={password}
            onChange={event =>
              setPassword(event.target.value)
            }
            autoComplete="current-password"
            required
            minLength={12}
            maxLength={256}
            disabled={busy}
            autoFocus
            placeholder="Enter your operator password"
            style={{
              marginTop: 7,
              width: "100%",
              border: "1px solid #dce7e3",
              borderRadius: 9,
              padding: 12
            }}
          />

        </label>

        <button
          className="primary"
          disabled={busy}
          style={{
            width: "100%",
            justifyContent: "center"
          }}
        >

          <LockKeyhole size={17} />

          {busy
            ? "Authenticating…"
            : "Sign in securely"}

        </button>

      </form>

      <p
        className="small-note"
        style={{
          marginTop: 18,
          lineHeight: 1.7
        }}
      >
        Use the AirSense operator password
        configured when starting the backend.
        Do not enter your PostgreSQL password
        or OpenWeather API key here.
      </p>

    </SecurityLayout>
  );
}


// ==================================================
// 5. AUTHENTICATION GATE
// ==================================================

export function SecurityGate({ children }) {

  const [session, setSession] =
    useState(null);

  const [error, setError] =
    useState("");

  const [revision, setRevision] =
    useState(0);

  const [worker, setWorker] =
    useState(null);

  const [workerError, setWorkerError] =
    useState("");

  const [logoutBusy, setLogoutBusy] =
    useState(false);


  // ----------------------------------------------
  // Check authentication on startup and every
  // 30 seconds while the application is open.
  // ----------------------------------------------

  useEffect(() => {

    let active = true;

    let timer;

    const controller =
      new AbortController();

    async function check() {

      let publicMode = false;
      try {

        const data = await request(

          "/auth/status",

          {
            signal: controller.signal
          }
        );

        publicMode = data.public_access === true;
        if (active) {

          setSession(data);

          setError("");
        }

      } catch (err) {

        if (active) {

          setError(err.message);
        }

      } finally {

        if (active && !publicMode) {

          timer = setTimeout(
            check,
            30000
          );
        }
      }
    }

    check();

    return () => {

      active = false;

      controller.abort();

      clearTimeout(timer);
    };

  }, [revision]);


  // ----------------------------------------------
  // Poll monitoring-worker health.
  // ----------------------------------------------

  const authenticated =
    session?.authenticated === true && session?.public_access !== true;

  useEffect(() => {

    if (!authenticated) {

      setWorker(null);

      setWorkerError("");

      return;
    }

    let active = true;

    let timer;

    const controller =
      new AbortController();

    async function checkWorker() {

      try {

        const data = await request(

          "/ops/worker",

          {
            signal: controller.signal
          }
        );

        if (active) {

          setWorker(data);

          setWorkerError("");
        }

      } catch (err) {

        if (active) {

          if (err.status === 401) {

            setSession(previous => ({

              ...previous,

              authenticated: false
            }));

          } else {

            setWorkerError(

              "Worker health unavailable."
            );
          }
        }

      } finally {

        if (active) {

          timer = setTimeout(

            checkWorker,

            30000
          );
        }
      }
    }

    checkWorker();

    return () => {

      active = false;

      controller.abort();

      clearTimeout(timer);
    };

  }, [authenticated]);


  function loginSuccess() {

    setSession({

      enabled: true,

      authenticated: true
    });

    setError("");

    setRevision(value => value + 1);
  }


  async function logout() {

    if (logoutBusy) return;

    setLogoutBusy(true);

    setError("");

    try {

      await request(

        "/auth/logout",

        {
          method: "POST"
        }
      );

      setSession({

        enabled: true,

        authenticated: false
      });

      setRevision(value => value + 1);

    } catch (err) {

      if (err.status === 401) {

        setSession({

          enabled: true,

          authenticated: false
        });

      } else {

        setError(err.message);
      }

    } finally {

      setLogoutBusy(false);
    }
  }


  // ----------------------------------------------
  // Initial connection state
  // ----------------------------------------------

  if (!session) {

    return (

      <SecurityLayout>

        <h2>
          Connecting to AirSense
        </h2>

        <p
          className="small-note"
          style={{ margin: "14px 0" }}
        >
          {error ||
            "Checking application security…"}
        </p>

        <button
          className="secondary"
          onClick={() =>
            setRevision(value => value + 1)
          }
        >
          <RefreshCw size={16} />
          Retry connection
        </button>

      </SecurityLayout>
    );
  }


  // ----------------------------------------------
  // Require operator authentication
  // ----------------------------------------------

  if (!session.public_access && !session.authenticated) {

    return (

      <LoginScreen
        onSuccess={loginSuccess}
      />
    );
  }


  // ----------------------------------------------
  // Render the existing complete application
  // ----------------------------------------------

  return (

    <SessionContext.Provider
      value={{

        session,

        worker,

        workerError,

        error,

        logout,

        logoutBusy
      }}
    >

      {children}

    </SessionContext.Provider>
  );
}


// ==================================================
// 6. SIDEBAR SESSION AND WORKER CONTROLS
// ==================================================

export function usePublicAccess() {
  return useContext(SessionContext)?.session?.public_access === true;
}

export function SessionControls() {

  const context =
    useContext(SessionContext);

  if (!context) return null;

  const {

    session,

    worker,

    workerError,

    error,

    logout,

    logoutBusy

  } = context;

  if (session.public_access) {
    return <div className="side-status"><ShieldCheck size={15} /> Public access · No login required</div>;
  }

  const healthy =

    !workerError

    && worker?.fresh === true;

  const state = workerError

    ? "Unavailable"

    : worker?.state

      ? worker.state.replaceAll("_", " ")

      : "Checking";

  return (

    <div
      style={{
        marginTop: 12,
        padding: "12px 0",
        borderTop:
          "1px solid rgba(255,255,255,.13)"
      }}
    >

      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 7,
          color: "#d8ebe7",
          fontSize: 12
        }}
      >

        <ShieldCheck size={15} />

        {session.enabled

          ? "Authenticated session"

          : "Development security disabled"}

      </div>

      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 7,
          marginTop: 12,
          fontSize: 12,
          color: healthy
            ? "#8fddbc"
            : "#ebcd8d"
        }}
      >

        <Activity size={15} />

        <span
          style={{
            textTransform: "capitalize"
          }}
        >
          Worker: {state}
        </span>

      </div>

      {healthy && worker?.active_city && (

        <small
          style={{
            display: "block",
            color: "#b7ccd0",
            marginTop: 6
          }}
        >
          Processing {worker.active_city}
        </small>
      )}

      {healthy && worker?.next_run_at && (

        <small
          style={{
            display: "block",
            color: "#b7ccd0",
            marginTop: 6
          }}
        >
          Next cycle: {" "}

          {new Date(
            worker.next_run_at
          ).toLocaleTimeString(undefined, {

            hour: "2-digit",

            minute: "2-digit"
          })}

        </small>
      )}

      {error && (

        <small
          role="alert"
          style={{
            display: "block",
            color: "#ebcd8d",
            marginTop: 10
          }}
        >
          {error}
        </small>
      )}

      {session.enabled && (

        <button
          type="button"
          disabled={logoutBusy}
          onClick={logout}
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            width: "100%",
            marginTop: 14,
            padding: 10,
            borderRadius: 8,
            border:
              "1px solid rgba(255,255,255,.18)",
            background:
              "rgba(255,255,255,.06)",
            color: "#e3efed",
            cursor: "pointer",
            fontSize: 12
          }}
        >

          <LogOut size={15} />

          {logoutBusy

            ? "Signing out…"

            : "Sign out"}

        </button>
      )}

    </div>
  );
}