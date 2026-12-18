// Handle password authentication, invitations and Google OAuth.
import { OAuth2Client } from "google-auth-library";
import * as auth from "./auth.js";
import { fail } from "./store.js";
export async function startLogin({
  p,
  req,
  res,
  store,
  send,
  engine,
  cookie,
  dummy,
  body,
  url,
  secure,
  origin,
  cookieValue,
  safeEqual,
}) {
  if (p === "/api/auth/login" && req.method === "POST") {
    const b = await body(req, 10000),
      email = String(b.email || "")
        .trim()
        .toLowerCase();
    await auth.throttle(store, "ip:" + req.socket.remoteAddress);
    await auth.throttle(store, "email:" + email);
    const user = await store.one(
      "SELECT * FROM users WHERE email=? AND disabled=0",
      email,
    );
    const ok = await auth.matches(
      String(b.password || "").slice(0, 256),
      user?.password || dummy,
    );
    if (!user || !ok) fail(401, "Invalid email or password.");
    const s = await auth.session(store, user);
    res.setHeader("Set-Cookie", cookie(s.token));
    delete s.token;
    return send(s);
  }
  if (p === "/api/invite/exchange" && req.method === "POST") {
    await auth.throttle(store, "invite:" + req.socket.remoteAddress);
    const b = await body(req, 10000),
      invite = await store.one(
        "SELECT i.*,u.email,u.role,u.tenant,u.disabled FROM invites i JOIN users u ON u.id=i.user_id WHERE i.hash=? AND i.expires>? AND i.used=0",
        auth.hash(String(b.token || "")),
        Date.now(),
      );
    if (!invite || invite.disabled)
      fail(403, "Invitation expired or unavailable.");
    const claim = auth.secret(),
      csrf = auth.secret();
    await store.run(
      "INSERT INTO claims VALUES(?,?,?,?)",
      auth.hash(claim),
      invite.hash,
      csrf,
      Date.now() + 600000,
    );
    res.setHeader(
      "Set-Cookie",
      `invite_claim=${claim}; HttpOnly; SameSite=Lax; Path=/; Max-Age=600${secure ? "; Secure" : ""}`,
    );
    return send({
      email: invite.email,
      role: invite.role,
      csrf,
      company: (await engine.config({ tenant: invite.tenant })).config.company
        .name,
    });
  }
  if (p === "/api/invite/activate" && req.method === "POST") {
    const b = await body(req, 10000),
      claim = await store.one(
        "SELECT c.*,i.user_id FROM claims c JOIN invites i ON i.hash=c.invite_hash WHERE c.hash=? AND c.expires>? AND i.expires>? AND i.used=0",
        auth.hash(cookieValue(req, "invite_claim") || ""),
        Date.now(),
        Date.now(),
      );
    if (!claim || !safeEqual(req.headers["x-csrf-token"], claim.csrf))
      fail(403, "Invitation claim expired.");
    const password = await auth.passwordHash(b.password);
    await store.batch([
      {
        sql: "UPDATE invites SET used=1 WHERE hash=? AND used=0",
        params: [claim.invite_hash],
        expect: 1,
      },
      {
        sql: "UPDATE users SET password=?,must_change=0,version=version+1 WHERE id=? AND disabled=0 AND must_change=1",
        params: [password, claim.user_id],
        expect: 1,
      },
      {
        sql: "DELETE FROM sessions WHERE user_id=?",
        params: [claim.user_id],
      },
      { sql: "DELETE FROM claims WHERE hash=?", params: [claim.hash] },
    ]);
    const s = await auth.session(
      store,
      await store.one("SELECT * FROM users WHERE id=?", claim.user_id),
    );
    res.setHeader("Set-Cookie", [
      cookie(s.token),
      "invite_claim=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0",
    ]);
    delete s.token;
    return send(s);
  }
  if (p === "/api/auth/google/start" && req.method === "GET") {
    if (!process.env.GOOGLE_CLIENT_ID || !process.env.GOOGLE_CLIENT_SECRET)
      fail(503, "Configure Google sign-in.");
    const client = new OAuth2Client(
        process.env.GOOGLE_CLIENT_ID,
        process.env.GOOGLE_CLIENT_SECRET,
        origin + "/api/auth/google/callback",
      ),
      state = auth.secret(),
      nonce = auth.secret(),
      { codeVerifier, codeChallenge } =
        await client.generateCodeVerifierAsync();
    const claim = await store.one(
      "SELECT c.invite_hash FROM claims c JOIN invites i ON i.hash=c.invite_hash WHERE c.hash=? AND c.expires>? AND i.expires>? AND i.used=0",
      auth.hash(cookieValue(req, "invite_claim") || ""),
      Date.now(),
      Date.now(),
    );
    await store.run(
      "INSERT INTO oauth VALUES(?,?,?,?,?)",
      auth.hash(state),
      nonce,
      codeVerifier,
      Date.now() + 300000,
      claim?.invite_hash || null,
    );
    res.setHeader(
      "Set-Cookie",
      `oauth=${state}; HttpOnly; SameSite=Lax; Path=/api/auth/google; Max-Age=300${secure ? "; Secure" : ""}`,
    );
    res.writeHead(302, {
      Location: client.generateAuthUrl({
        scope: ["openid", "email", "profile"],
        state,
        nonce,
        code_challenge: codeChallenge,
        code_challenge_method: "S256",
      }),
    });
    return res.end();
  }
  if (p === "/api/auth/google/callback" && req.method === "GET") {
    const state = url.searchParams.get("state") || "";
    if (!safeEqual(state, cookieValue(req, "oauth")))
      fail(403, "Google sign-in mismatch.");
    const saved = await store.one(
      "SELECT * FROM oauth WHERE hash=? AND expires>?",
      auth.hash(state),
      Date.now(),
    );
    if (!saved) fail(403, "Google sign-in expired.");
    await store.run("DELETE FROM oauth WHERE hash=?", auth.hash(state));
    const client = new OAuth2Client(
      process.env.GOOGLE_CLIENT_ID,
      process.env.GOOGLE_CLIENT_SECRET,
      origin + "/api/auth/google/callback",
    );
    const { tokens } = await client.getToken({
      code: url.searchParams.get("code"),
      codeVerifier: saved.verifier,
    });
    const ticket = await client.verifyIdToken({
      idToken: tokens.id_token,
      audience: process.env.GOOGLE_CLIENT_ID,
    });
    const g = ticket.getPayload();
    if (!g.email_verified || g.nonce !== saved.nonce)
      fail(403, "Google identity not verified.");
    let u = await store.one(
      "SELECT * FROM users WHERE email=? AND disabled=0",
      String(g.email).toLowerCase(),
    );
    if (!u || (u.google_sub && u.google_sub !== g.sub))
      fail(403, "Google account unavailable.");
    if (u.must_change) {
      const invite =
        saved.invite_hash &&
        (await store.one(
          "SELECT * FROM invites WHERE hash=? AND user_id=? AND used=0 AND expires>?",
          saved.invite_hash,
          u.id,
          Date.now(),
        ));
      if (!invite) fail(403, "Activate your invitation first.");
      await store.batch([
        {
          sql: "UPDATE invites SET used=1 WHERE hash=? AND used=0",
          params: [invite.hash],
          expect: 1,
        },
        {
          sql: "UPDATE users SET google_sub=?,password='!google-only!',must_change=0,version=version+1 WHERE id=? AND disabled=0 AND must_change=1",
          params: [g.sub, u.id],
          expect: 1,
        },
      ]);
      u = await store.one("SELECT * FROM users WHERE id=?", u.id);
    } else
      await store.run("UPDATE users SET google_sub=? WHERE id=?", g.sub, u.id);
    const s = await auth.session(store, u);
    res.setHeader("Set-Cookie", cookie(s.token));
    res.writeHead(302, { Location: "/" });
    return res.end();
  }
  fail(405, "Unsupported authentication method.");
}
