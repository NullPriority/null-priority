import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import "./service-notices.css";

const contact = import.meta.env.VITE_PRIVACY_EMAIL?.trim() || "null-priority@outlook.com";

function Privacy() {
  return <>
    <h3>Accounts and activity</h3>
    <p>Even as a guest, you have a server ID and a display name. Other players can see your name and online status.
      New player profiles appear in search by default. Your public profile includes your level and recorded activity. You can turn off discovery in Your profile.
      If you choose Discord, Google or Apple, we use your provider ID to recognize your account. Discord also
      provides your profile name. Email sign-in sends a one-time code to the address you enter.
      Administrators can see your last login and last activity to monitor service use.</p>
    <h3>Cookies and browser storage</h3>
    <p>Cookies keep you signed in and protect requests. Local and tab storage remember settings, room invites and
      session details. Sign out on shared devices. Clearing site data can lose guest access and does not erase server records.</p>
    <h3>Play and sharing</h3>
    <p>The server saves decks, artwork, social activity and match records for play, recovery and replay.
      Public decks, galleries, spectator views and shared links can expose content outside your table.
      Bug reports are public on GitHub and may include match details and recent public actions. Leave personal information out.</p>
    <h3>External services</h3>
    <p>Cloudflare helps deliver the site and may process IP addresses, requests and page performance data. Card lookups and deck imports can contact Scryfall
      or the source site. Where enabled, AI providers may process game context or artwork prompts and reference
      images. Administrators can review AI usage by match and seat.</p>
    <h3>Retention and requests</h3>
    <p>Returning in the same browser renews your guest sign-in for up to a year. Saved content, match history and activity records can remain
      after expiry. For retention details or to ask for access, correction or deletion, contact the site operator
      {contact && <> at <a href={"mailto:" + contact}>{contact}</a></>}. Keep requests out of public bug reports.</p>
  </>;
}

function Terms() {
  return <>
    <p>Use Null Priority for casual play, practice and deck testing. Card data and rules handling may be incomplete
      or incorrect. Check official rules for organized play. Prints are playtest aids. Never sell or present them as genuine cards.</p>
    <h3>Playing together</h3>
    <p>Respect other players. Do not harass, impersonate, spam, bypass access or usage limits, or disrupt games.
      Keep private links and other players’ personal information private.</p>
    <h3>Content and rights</h3>
    <p>Only submit content you have the right to use. You allow the operator to store, process and display it
      to provide the features and sharing options you choose. Others may keep copies of shared material.</p>
    <p>Magic: The Gathering and related card names, rules text, symbols and artwork belong to Wizards of the Coast LLC
      and their respective owners. © Wizards of the Coast LLC. The software license grants no rights to third-party
      material. Scryfall provides card data and image references and does not endorse Null Priority.</p>
    <a href="https://company.wizards.com/en/legal/fancontentpolicy" target="_blank" rel="noopener noreferrer">Wizards’ Fan Content Policy</a>
  </>;
}

export function ServiceNotices({ entry = false }: { entry?: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [privacy, setPrivacy] = useState(false);
  function open(showPrivacy: boolean) {
    flushSync(() => setPrivacy(showPrivacy));
    dialog.current?.showModal();
  }
  return <footer className="service-notices">
    <div>Null Priority is an unofficial, fan-built playtesting platform. Wizards of the Coast does not sponsor,
      endorse or approve this project and is not affiliated with it.</div>
    <div>Magic: The Gathering and related materials &copy; Wizards of the Coast LLC. Other artwork belongs to its respective owners.
      {" "}<a href="https://company.wizards.com/en/legal/fancontentpolicy" target="_blank" rel="noopener noreferrer">Fan Content Policy</a></div>
    <div>{entry && "By continuing, you agree to the "}
      <button type="button" onClick={() => open(false)}>Terms and Conditions</button>
      {entry ? ". Read our " : " · "}
      <button type="button" onClick={() => open(true)}>Privacy Notice</button>{entry && "."}
    </div>
    <dialog ref={dialog} aria-labelledby="notice-title">
      <form method="dialog"><button type="submit">Close</button></form>
      <h2 id="notice-title">{privacy ? "Privacy Notice" : "Terms and Conditions"}</h2>
      {privacy ? <Privacy /> : <Terms />}
    </dialog>
  </footer>;
}
