import { allowed, families, slots, styleFor, themes, type Loadout } from "./motion/effectLibrary";

export function SpellStyles({ value, change }: { value: Loadout; change: (style: Loadout) => void }) {
  return (
    <details className="meridian-spell-styles">
      <summary>Spell effects</summary>
      <div>
        {slots.map((key) => (
          <label key={key}>
            {families[key]}
            <select
              value={styleFor(key, value)}
              onChange={(event) => {
                const skin = allowed[key].find((id) => id === event.currentTarget.value);
                if (skin) change({ ...value, [key]: skin });
              }}
            >
              {allowed[key].map((id) => (
                <option key={id} value={id}>
                  {themes[id].label}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <small>These choices change the effects you see on this device.</small>
    </details>
  );
}
