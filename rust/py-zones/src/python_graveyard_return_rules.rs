//! Versioned graveyard return admission and closed caster/selection checks.

use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyInt, PyList, PySet, PyString, PyTuple};

use np_python_bridge::python_recursion::RecursiveCall;
use np_python_bridge::python_scalar_bridge::{
    Value, attr, call, exact_fields, exact_int, fields, get, map, sequence, string, truth, tuple,
    values,
};

pub(super) const RULES: &str = "quorune.rules.graveyard_return_choices";
const IMMUTABLE: &str = "quorune.replacement.immutable";
const MILL: &str = "quorune.rules.mill_capability_shapes";
const ZONE: &str = "quorune.public_zone_moves";

const OPERATION: &str = "choose_own_graveyard_return";
pub(super) const RETURN_VERSION_FIELD: &str = "each_graveyard_return_version";
pub(super) const RETURN_MECHANIC: &str = "each-graveyard-return-after-mill";
const RETURN_CAPABILITY: &str = "zone.reanimate.each_graveyard_choice";
const PAIRED_FIELD: &str = "graveyard_return_pair";

fn error(message: &str) -> PyErr {
    PyValueError::new_err(message.to_owned())
}

fn empty_tuple(py: Python<'_>) -> Value<'_> {
    PyTuple::empty(py).into_any()
}

fn strings<'py>(py: Python<'py>, rows: &[&str]) -> PyResult<Value<'py>> {
    tuple(
        py,
        &rows.iter().map(|row| string(py, row)).collect::<Vec<_>>(),
    )
}

fn typed_string<'py>(py: Python<'py>, value: &Value<'py>, nonempty: bool) -> PyResult<bool> {
    Ok(value.get_type().is(&py.get_type::<PyString>()) && (!nonempty || value.len()? != 0))
}

fn typed_integer(value: &Value<'_>) -> bool {
    value.get_type().is(&value.py().get_type::<PyInt>())
}

fn tuple_has_only_strings(value: &Value<'_>, nonempty_strings: bool) -> PyResult<bool> {
    if !value.get_type().is(&value.py().get_type::<PyTuple>()) {
        return Ok(false);
    }
    for item in value.try_iter()? {
        if !typed_string(value.py(), &item?, nonempty_strings)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn same<'py>(value: &Value<'py>, other: &Value<'py>) -> PyResult<bool> {
    let cls = attr(value.py(), IMMUTABLE, "FrozenMap")?;
    cls.call1((value,))?.eq(cls.call1((other,))?)
}

fn scoped_kwargs<'py>(
    py: Python<'py>,
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Bound<'py, PyDict>> {
    Ok(fields!(py, "effects" => effects, "target_schema" => target, "mechanic_ids" => mechanics))
}

fn version_is(version: &Value<'_>, number: i64) -> PyResult<bool> {
    version.eq(number)
}

fn matches_version(version: &Value<'_>, constant: &str) -> PyResult<bool> {
    version.eq(attr(version.py(), RULES, constant)?)
}

fn types_are(types: &Value<'_>, names: &[&str]) -> PyResult<bool> {
    types.eq(strings(types.py(), names)?)
}

pub(super) fn make_public_return_choice<'py>(
    player: &Value<'py>,
    single: bool,
) -> PyResult<Value<'py>> {
    let fields = PyDict::new(player.py());
    fields.set_item("op", "choose_option")?;
    fields.set_item("player", player)?;
    fields.set_item(RETURN_VERSION_FIELD, if single { 2 } else { 1 })?;
    Ok(fields.into_any())
}

pub(super) fn public_return_single(effect: &Value<'_>) -> PyResult<bool> {
    exact_int(&get(effect, RETURN_VERSION_FIELD)?, 2)
}

fn is_marked(effect: &Value<'_>, marker: &str) -> PyResult<bool> {
    Ok(map(effect)? && get(effect, "op")?.eq("choose_option")? && effect.contains(marker)?)
}

fn uses_public_return_stage(effect: &Value<'_>) -> PyResult<bool> {
    if is_marked(effect, RETURN_VERSION_FIELD)? {
        return Ok(true);
    }
    Ok(map(effect)?
        && get(effect, "op")?.eq("add_subtype")?
        && effect.contains("schema_version")?
        && (get(effect, "schema_version")?.eq(attr(
            effect.py(),
            "quorune.zone_object_subtype_grants",
            "LOCKED_CREATURE_SUBTYPE_VERSION",
        )?)? || effect.contains("controller")?))
}

fn all_graveyard_spell_dependencies<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    let length = effects.len()?;
    if !matches!(length, 2 | 3) || !target.is_none() || !mechanics.contains(RETURN_MECHANIC)? {
        return Ok(empty_tuple(py));
    }
    let mill = effects.get_item(0)?;
    let choice = effects.get_item(1)?;
    let single = length == 2;
    let expected = make_public_return_choice(&string(py, "$controller"), single)?;
    if !exact_fields(&mill, &["op", "scope", "count"])?
        || !get(&mill, "op")?.eq("mill")?
        || !get(&mill, "scope")?.eq("all_active_players")?
        || !choice.eq(expected)?
        || !exact_int(
            &get(&choice, RETURN_VERSION_FIELD)?,
            if single { 2 } else { 1 },
        )?
        || single && !typed_integer(&get(&mill, "count")?)
    {
        return Ok(empty_tuple(py));
    }
    if !single {
        if let Err(error) = call(
            py,
            "quorune.zone_object_subtype_grants",
            "locked_creature_subtype_from_effect",
            (effects.get_item(2)?,),
            None,
        ) {
            if error.is_instance_of::<PyTypeError>(py) || error.is_instance_of::<PyValueError>(py) {
                return Ok(empty_tuple(py));
            }
            return Err(error);
        }
    }
    let kwargs = scoped_kwargs(py, &tuple(py, &[mill])?, target, mechanics)?;
    let mut deps = values(&call(
        py,
        MILL,
        "fixed_mill_node_capabilities",
        (),
        Some(&kwargs),
    )?)?;
    if deps.is_empty() {
        return Ok(empty_tuple(py));
    }
    deps.extend([
        string(py, RETURN_CAPABILITY),
        string(py, "zone.move.fixed_public_set"),
    ]);
    if !single {
        deps.push(attr(
            py,
            "quorune.zone_object_subtype_grants",
            "LOCKED_CREATURE_SUBTYPE_CAPABILITY",
        )?);
    }
    tuple(py, &deps)
}

fn native_return_option<'py>(selection: &Value<'py>, name: &str) -> PyResult<bool> {
    let py = selection.py();
    let version = selection.getattr("schema_version")?;
    let types = selection.getattr("types_any")?;
    let no_subtype = selection.getattr("excluded_creature_subtype")?.is_none();
    let maximum = selection.getattr("mana_value_max")?;
    let exact_creature = || types_are(&types, &["creature"]);
    let between_0_20 = |value: &Value<'py>| -> PyResult<bool> {
        Ok(typed_integer(value) && value.ge(0)? && value.le(20)?)
    };
    Ok(match name {
        "defending_nonland" => {
            matches_version(&version, "DEFENDING_NONLAND_RETURN_VERSION")? && types.len()? == 0
        }
        "greatest_power" => version_is(&version, 2)?,
        "returns_after_group_sacrifice" => grouped_sacrifice_selection(&version)?,
        "returns_to_hand_after_group_sacrifice" => {
            matches_version(&version, "HAND_CHOICE_VERSION")?
        }
        "returns_to_battlefield_after_group_sacrifice" => {
            matches_version(&version, "GROUPED_RETURN_CHOICE_VERSION")?
        }
        "artifact_creature_return" => {
            matches_version(&version, "ARTIFACT_CREATURE_RETURN_VERSION")?
                && types.len()? == 0
                && no_subtype
                && maximum.is_none()
                && exact_int(&selection.getattr("total_mana_value_max")?, 6)?
        }
        "combined_mana_value_return" => {
            (matches_version(&version, "COMBINED_MANA_VALUE_RETURN_VERSION")?
                && exact_creature()?
                && no_subtype
                && maximum.is_none()
                && between_0_20(&selection.getattr("total_mana_value_max")?)?)
                || native_return_option(selection, "artifact_creature_return")?
        }
        "different_name_permanents" => {
            matches_version(&version, "DIFFERENT_NAME_SELECTION_VERSION")?
                && types.eq(attr(py, RULES, "PERMANENT_TYPES")?)?
                && no_subtype
                && maximum.is_none()
        }
        "committed_creature_return" => {
            let count = selection.getattr("committed_count")?;
            matches_version(&version, "COMMITTED_GRAVEYARD_RETURN_VERSION")?
                && exact_creature()?
                && no_subtype
                && maximum.is_none()
                && typed_integer(&count)
                && count.gt(0)?
        }
        "returns_tapped_land" => {
            matches_version(&version, "TAPPED_LAND_RETURN_VERSION")?
                && types_are(&types, &["land"])?
                && maximum.is_none()
                && no_subtype
        }
        "mandatory_creature_battlefield_return" => {
            matches_version(&version, "MANDATORY_CREATURE_BATTLEFIELD_RETURN_VERSION")?
                && exact_creature()?
                && no_subtype
                && maximum.is_none()
        }
        "bounded_battlefield_return" => {
            matches_version(&version, "BOUNDED_BATTLEFIELD_RETURN_VERSION")?
                && exact_creature()?
                && no_subtype
                && between_0_20(&maximum)?
        }
        "mandatory_hand_return" => {
            if matches_version(&version, "LAND_OR_SUBTYPE_DRAW_VERSION")? {
                return Ok(types_are(&types, &["land"])? && no_subtype && maximum.is_none());
            }
            (matches_version(&version, "MANDATORY_CREATURE_OR_PLANESWALKER_VERSION")?
                || matches_version(
                    &version,
                    "_RETAINED_MANDATORY_CREATURE_OR_PLANESWALKER_VERSION",
                )?)
                && types_are(&types, &["creature", "planeswalker"])?
                && no_subtype
                && maximum.is_none()
        }
        "returns_to_battlefield" => any_option(
            selection,
            &[
                "mandatory_creature_battlefield_return",
                "bounded_battlefield_return",
                "returns_tapped_land",
                "different_name_permanents",
                "committed_creature_return",
                "combined_mana_value_return",
                "returns_to_battlefield_after_group_sacrifice",
            ],
        )?,
        "required" => any_option(
            selection,
            &[
                "mandatory_creature_battlefield_return",
                "greatest_power",
                "mandatory_hand_return",
                "defending_nonland",
                "committed_creature_return",
            ],
        )?,
        _ => return Err(error("Unknown graveyard return selection role")),
    })
}

fn any_option(selection: &Value<'_>, choices: &[&str]) -> PyResult<bool> {
    for option in choices {
        if native_return_option(selection, option)? {
            return Ok(true);
        }
    }
    Ok(false)
}

fn grouped_sacrifice_selection(version: &Value<'_>) -> PyResult<bool> {
    Ok(typed_integer(version)
        && attr(version.py(), RULES, "GROUPED_RETURN_CHOICE_VERSIONS")?.contains(version)?)
}

fn validate_selection(selection: &Value<'_>) -> PyResult<()> {
    let py = selection.py();
    let version = selection.getattr("schema_version")?;
    let types = selection.getattr("types_any")?;
    let excluded = selection.getattr("excluded_object_ids")?;
    let max = selection.getattr("mana_value_max")?;
    let excluded_subtype = selection.getattr("excluded_creature_subtype")?;
    let disjoint = attr(py, RULES, "_DISJOINT_RETURN_VERSIONS")?.contains(&version)?;
    if !typed_integer(&version)
        || !(version.le(3)? && version.ge(1)?
            || disjoint
            || matches_version(&version, "DEFENDING_NONLAND_RETURN_VERSION")?
            || grouped_sacrifice_selection(&version)?)
    {
        return Err(error(
            "Graveyard return requires a supported selection version",
        ));
    }
    if !tuple_has_only_strings(&types, false)? {
        return Err(error(
            "Graveyard return needs one closed card-type predicate",
        ));
    }
    let alternate = selection.getattr("alternate_subtype")?;
    if matches_version(&version, "LAND_OR_SUBTYPE_DRAW_VERSION")? {
        if !typed_string(py, &alternate, false)?
            || !call(
                py,
                "quorune.creature_subtypes",
                "canonical_creature_subtype",
                (&alternate,),
                None,
            )?
            .eq(&alternate)?
        {
            return Err(error(
                "Land alternative requires a canonical creature subtype",
            ));
        }
    } else if !alternate.is_none() {
        return Err(error("Unexpected alternate graveyard subtype"));
    }
    if !selection.getattr("committed_count")?.is_none()
        && !native_return_option(selection, "committed_creature_return")?
    {
        return Err(error(
            "A committed graveyard return requires a positive sacrifice count",
        ));
    }
    if !selection.getattr("total_mana_value_max")?.is_none()
        && !native_return_option(selection, "combined_mana_value_return")?
    {
        return Err(error(
            "Combined return requires an exact nonnegative total mana-value maximum",
        ));
    }
    if native_return_option(selection, "returns_after_group_sacrifice")? {
        if !types.eq(attr(py, RULES, "PERMANENT_TYPES")?)?
            || !excluded_subtype.is_none()
            || !max.is_none()
            || !tuple_has_only_strings(&excluded, true)?
            || PySet::new(py, values(&excluded)?)?.len() != excluded.len()?
        {
            return Err(error(
                "The grouped sacrifice return keeps its exact permanent domain and physical exclusions",
            ));
        }
        return Ok(());
    }
    if truth(&excluded)? {
        return Err(error(
            "Only the grouped sacrifice return can maintain paid physical exclusions",
        ));
    }
    if native_return_option(selection, "defending_nonland")? {
        if !excluded_subtype.is_none() || !max.is_none() {
            return Err(error(
                "Defending return requires its exact nonland card domain",
            ));
        }
        return Ok(());
    }
    if disjoint {
        if !any_option(
            selection,
            &["mandatory_hand_return", "returns_to_battlefield"],
        )? {
            return Err(error(
                "Graveyard return requires an exact mandatory hand or bounded battlefield selection",
            ));
        }
        return Ok(());
    }
    if version_is(&version, 3)? {
        if !types_are(&types, &["creature", "planeswalker"])?
            || !typed_string(py, &excluded_subtype, false)?
            || !call(
                py,
                "quorune.creature_subtypes",
                "canonical_creature_subtype",
                (&excluded_subtype,),
                None,
            )?
            .eq(&excluded_subtype)?
        {
            return Err(error(
                "Qualified return needs an excluded creature subtype and a planeswalker branch",
            ));
        }
    } else if !attr(py, RULES, "_TYPES")?.contains(&types)? || !excluded_subtype.is_none() {
        return Err(error(
            "Graveyard return needs one closed positive card-type predicate",
        ));
    }
    if !max.is_none() {
        return Err(error(
            "Hand return cannot carry a battlefield mana-value maximum",
        ));
    }
    if native_return_option(selection, "greatest_power")? && !types_are(&types, &["creature"])? {
        return Err(error("Greatest-power return selects only creature cards"));
    }
    Ok(())
}

fn selection_to_dict<'py>(value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    let types = PyList::new(py, values(&value.getattr("types_any")?)?)?;
    let result =
        fields!(py, "schema_version" => value.getattr("schema_version")?, "types_any" => types);
    let subtype = value.getattr("excluded_creature_subtype")?;
    let alternate = value.getattr("alternate_subtype")?;
    if !alternate.is_none() {
        result.set_item("alternate_subtype", alternate)?;
    }
    if !subtype.is_none() {
        result.set_item("excluded_creature_subtype", subtype)?;
    }
    for (feature, field) in [
        ("bounded_battlefield_return", "mana_value_max"),
        ("committed_creature_return", "committed_count"),
        ("combined_mana_value_return", "total_mana_value_max"),
    ] {
        if native_return_option(value, feature)? {
            result.set_item(field, value.getattr(field)?)?;
        }
    }
    if native_return_option(value, "returns_after_group_sacrifice")? {
        result.set_item(
            "excluded_object_ids",
            PyList::new(py, values(&value.getattr("excluded_object_ids")?)?)?,
        )?;
    }
    Ok(result.into_any())
}

fn selection_from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
    let py = value.py();
    if !map(value)? {
        return Err(error("Graveyard return selection fields are closed"));
    }
    let mut fields = vec!["schema_version", "types_any"];
    let version = get(value, "schema_version")?;
    if matches_version(&version, "LAND_OR_SUBTYPE_DRAW_VERSION")? {
        fields.push("alternate_subtype");
    }
    if version_is(&version, 3)? {
        fields.push("excluded_creature_subtype");
    }
    for (constant, field, message) in [
        (
            "BOUNDED_BATTLEFIELD_RETURN_VERSION",
            "mana_value_max",
            "Battlefield return requires an explicit integer mana-value maximum",
        ),
        (
            "COMMITTED_GRAVEYARD_RETURN_VERSION",
            "committed_count",
            "A committed graveyard return requires an exact integer sacrifice count",
        ),
    ] {
        if matches_version(&version, constant)? && value.contains(field)? {
            if !typed_integer(&get(value, field)?) {
                return Err(error(message));
            }
            fields.push(field);
        }
    }
    if matches_version(&version, "COMBINED_MANA_VALUE_RETURN_VERSION")?
        || matches_version(&version, "ARTIFACT_CREATURE_RETURN_VERSION")?
    {
        fields.push("total_mana_value_max");
    }
    if grouped_sacrifice_selection(&version)? {
        if !sequence(&get(value, "excluded_object_ids")?) {
            return Err(error(
                "The potential return keeps its paid physical identities",
            ));
        }
        fields.push("excluded_object_ids");
    }
    let types = get(value, "types_any")?;
    if !exact_fields(value, &fields)? || !sequence(&types) {
        return Err(error("Graveyard return selection fields are closed"));
    }
    let kwargs = fields!(py,
        "schema_version" => version, "excluded_creature_subtype" => get(value, "excluded_creature_subtype")?,
        "alternate_subtype" => get(value, "alternate_subtype")?,
        "mana_value_max" => get(value, "mana_value_max")?, "committed_count" => get(value, "committed_count")?,
        "total_mana_value_max" => get(value, "total_mana_value_max")?,
        "excluded_object_ids" => PyTuple::new(py, values(&value.call_method1("get", ("excluded_object_ids", PyTuple::empty(py)))?)?)?);
    class.call((PyTuple::new(py, values(&types)?)?,), Some(&kwargs))
}

fn selection_query<'py>(selection: &Value<'py>) -> PyResult<Value<'py>> {
    let py = selection.py();
    let zone = ("graveyard",);
    let kwargs = if native_return_option(selection, "defending_nonland")? {
        fields!(py, "zones" => zone, "excluded_types" => ("land",), "token" => false)
    } else if native_return_option(selection, "artifact_creature_return")? {
        fields!(py, "zones" => zone, "types_all" => ("artifact", "creature"), "token" => false,
            "mana_value_max" => selection.getattr("total_mana_value_max")?)
    } else if !selection.getattr("alternate_subtype")?.is_none() {
        // The union includes noncreature kindred cards. Filter both branches in selection_matches.
        fields!(py, "zones" => zone, "token" => false)
    } else {
        let kw = fields!(py, "zones" => zone, "types_any" => selection.getattr("types_any")?);
        if native_return_option(selection, "returns_to_battlefield")? {
            let maximum = if native_return_option(selection, "combined_mana_value_return")? {
                "total_mana_value_max"
            } else {
                "mana_value_max"
            };
            kw.set_item("token", false)?;
            kw.set_item("mana_value_max", selection.getattr(maximum)?)?;
        }
        kw
    };
    call(
        py,
        "quorune.object_query",
        "ObjectQuerySpec",
        (),
        Some(&kwargs),
    )
}

fn zone_enum<'py>(py: Python<'py>, model: &str, name: &str) -> PyResult<Value<'py>> {
    attr(py, ZONE, model)?.getattr(name)
}

fn selection_public_set<'py>(selection: &Value<'py>) -> PyResult<Value<'py>> {
    let py = selection.py();
    let to_battlefield = native_return_option(selection, "returns_to_battlefield")?;
    let kwargs = fields!(py,
        "relation_axis" => zone_enum(py, "PublicZoneRelationAxis", "OWNER")?,
        "seat_relation" => zone_enum(py, "PublicZoneSeatRelation", "ACTOR")?,
        "schema_version" => 2,
        "battlefield_controller" => if to_battlefield { zone_enum(py, "PublicBattlefieldController", "OWNER")? }
                                    else { py.None().into_bound(py) });
    call(
        py,
        ZONE,
        "PublicZoneMoveSetSpec",
        (
            selection_query(selection)?,
            zone_enum(py, "PublicZoneOrigin", "GRAVEYARD")?,
            zone_enum(
                py,
                "PublicZoneDestination",
                if to_battlefield {
                    "BATTLEFIELD"
                } else {
                    "OWNER_HAND"
                },
            )?,
        ),
        Some(&kwargs),
    )
}

fn make_chosen_move<'py>(
    cards: &Value<'py>,
    source: &Value<'py>,
    variant: &str,
) -> PyResult<Value<'py>> {
    let py = cards.py();
    let own = matches!(variant, "land" | "different");
    let (query, schema_version) = match variant {
        "each" => (
            attr(py, RULES, "EACH_GRAVEYARD_RETURN_QUERY")?,
            attr(py, ZONE, "PUBLIC_EACH_GRAVEYARD_CHOSEN_RETURN_VERSION")?,
        ),
        "different" => (
            attr(py, RULES, "PERMANENT_QUERY")?,
            attr(py, RULES, "DIFFERENT_NAME_MOVE_VERSION")?,
        ),
        "land" | "paired" => {
            let kwargs = fields!(py, "zones" => ("graveyard",), "types_all" => (if own { "land" } else { "creature" },), "token" => false);
            (
                call(
                    py,
                    "quorune.object_query",
                    "ObjectQuerySpec",
                    (),
                    Some(&kwargs),
                )?,
                attr(
                    py,
                    ZONE,
                    if own {
                        "PUBLIC_CHOSEN_GRAVEYARD_TAPPED_LAND_VERSION"
                    } else {
                        "PUBLIC_CHOSEN_GRAVEYARD_RETURN_VERSION"
                    },
                )?,
            )
        }
        _ => return Err(error("Unknown selected graveyard return variant")),
    };
    let args = fields!(py, "query" => query,
        "origin" => zone_enum(py, "PublicZoneOrigin", "GRAVEYARD")?,
        "destination" => zone_enum(py, "PublicZoneDestination", "BATTLEFIELD")?,
        "relation_axis" => zone_enum(py, "PublicZoneRelationAxis", "OWNER")?,
        "seat_relation" => zone_enum(py, "PublicZoneSeatRelation", if own { "ACTOR" } else { "ANY" })?,
        "battlefield_controller" => zone_enum(py, "PublicBattlefieldController", if variant == "each" { "ACTOR" } else { "OWNER" })?,
        "battlefield_tapped" => variant == "land", "schema_version" => schema_version,
        "chosen_cards" => cards);
    let spec = call(py, ZONE, "PublicZoneMoveSetSpec", (), Some(&args))?.call_method0("to_dict")?;
    Ok(fields!(py, "op" => "move_public_zone_set", "source" => source, "set" => spec).into_any())
}

fn return_effect<'py>(py: Python<'py>, variant: &str, count: &Value<'py>) -> PyResult<Value<'py>> {
    if variant == "paired" {
        let result = fields!(py, "op" => "choose_option", "player" => "$controller");
        result.set_item(PAIRED_FIELD, fields!(py, "schema_version" => 1))?;
        return Ok(result.into_any());
    }
    let (types, version) = match variant {
        "mandatory" => (
            strings(py, &["creature", "planeswalker"])?,
            "MANDATORY_CREATURE_OR_PLANESWALKER_VERSION",
        ),
        "land" => (strings(py, &["land"])?, "TAPPED_LAND_RETURN_VERSION"),
        "different" => (
            attr(py, RULES, "PERMANENT_TYPES")?,
            "DIFFERENT_NAME_SELECTION_VERSION",
        ),
        "defending" => (empty_tuple(py), "DEFENDING_NONLAND_RETURN_VERSION"),
        "committed" => (
            strings(py, &["creature"])?,
            "COMMITTED_GRAVEYARD_RETURN_VERSION",
        ),
        _ => return Err(error("Unknown graveyard return effect variant")),
    };
    let params = fields!(py, "schema_version" => attr(py, RULES, version)?);
    if variant == "committed" {
        params.set_item("committed_count", count)?;
    }
    let selection = call(
        py,
        RULES,
        "GraveyardReturnSelection",
        (types,),
        Some(&params),
    )?
    .call_method0("to_dict")?;
    let body = fields!(py, "op" => OPERATION, "player" => "$controller", "selection" => selection);
    if variant == "defending" {
        body.set_item("graveyard_owner", "$controller")?;
        body.set_item("defender", "$context.defending_player")?;
        body.set_item("defender_chosen", false)?;
    }
    Ok(body.into_any())
}

fn valid_defending_chooser(
    actor: &Value<'_>,
    owner: &Value<'_>,
    defender: &Value<'_>,
    active_seats: &Value<'_>,
) -> PyResult<bool> {
    if !active_seats.contains(actor)? || !active_seats.contains(owner)? {
        return Ok(false);
    }
    if active_seats.contains(defender)? {
        return actor.eq(defender);
    }
    if !actor.eq(owner)? {
        return Ok(true);
    }
    for active in active_seats.try_iter()? {
        if !owner.eq(active?)? {
            return Ok(false);
        }
    }
    Ok(true)
}

fn validate_return<'py>(
    effect: &Value<'py>,
    actor: &Value<'py>,
    continuation: bool,
) -> PyResult<Value<'py>> {
    let py = effect.py();
    const BASE: &[&str] = &["op", "player", "selection"];
    const CONTINUATION: &[&str] = &[
        "_choice_actor",
        "_legal_refs",
        "_legal_logical_ids",
        "_stack_label",
    ];
    if !map(effect)? {
        return Err(error(
            "Graveyard return instruction fields or resolving player changed",
        ));
    }
    let selection = get(effect, "selection")?;
    let defending = if map(&selection)?
        && get(effect, "op")?.eq(OPERATION)?
        && matches_version(
            &get(&selection, "schema_version")?,
            "DEFENDING_NONLAND_RETURN_VERSION",
        )? {
        let domain = get(&selection, "types_any")?;
        sequence(&domain) && domain.len()? == 0
    } else {
        false
    };
    let mut fields = BASE.to_vec();
    if continuation {
        fields.extend(CONTINUATION);
    }
    if defending {
        if actor.is_none() {
            if !same(
                effect,
                &return_effect(py, "defending", &py.None().into_bound(py))?,
            )? || !get(effect, "defender_chosen")?.is(&PyBool::new(py, false))
            {
                return Err(error(
                    "Defending return requires its original attack and graveyard roles",
                ));
            }
        } else {
            fields.extend(["graveyard_owner", "defender", "defender_chosen"]);
            let (owner, defender, chosen) = (
                get(effect, "graveyard_owner")?,
                get(effect, "defender")?,
                get(effect, "defender_chosen")?,
            );
            if !exact_fields(effect, &fields)?
                || !get(effect, "player")?.eq(actor)?
                || !typed_string(py, &owner, true)?
                || !typed_string(py, &defender, true)?
                || !chosen.get_type().is(&py.get_type::<PyBool>())
                || (!truth(&chosen)? && !actor.eq(owner)?)
                || (continuation
                    && (!truth(&chosen)? || !get(effect, "_choice_actor")?.eq(actor)?))
            {
                return Err(error("Defending return chooser or owned graveyard changed"));
            }
        }
    } else {
        let expected = if actor.is_none() {
            string(py, "$controller")
        } else {
            actor.clone()
        };
        if !exact_fields(effect, &fields)?
            || !get(effect, "op")?.eq(OPERATION)?
            || !get(effect, "player")?.eq(expected)?
        {
            return Err(error(
                "Graveyard return instruction fields or resolving player changed",
            ));
        }
        if continuation && !get(effect, "_choice_actor")?.eq(actor)? {
            return Err(error("Graveyard return chooser changed"));
        }
    }
    selection_from_dict(&attr(py, RULES, "GraveyardReturnSelection")?, &selection)
}

fn return_node_dependencies<'py>(
    effects: &Value<'py>,
    target: &Value<'py>,
    mechanics: &Value<'py>,
) -> PyResult<Value<'py>> {
    let py = effects.py();
    for effect in effects.try_iter()? {
        if uses_public_return_stage(&effect?)? {
            return all_graveyard_spell_dependencies(effects, target, mechanics);
        }
    }
    if effects.len()? == 2
        && map(&effects.get_item(1)?)?
        && effects.get_item(1)?.contains("opponent_hand_return")?
    {
        let module = "quorune.rules.opponent_graveyard_return";
        let compiled = call(py, module, "compiled_return_sequence", (), None)?;
        let expected = compiled.get_item(1)?;
        if !mechanics.contains("own-graveyard-return-choice")?
            || !map(target)?
            || !map(&effects.get_item(0)?)?
            || !same(target, &compiled.get_item(2)?)?
            || !same(&effects.get_item(0)?, &expected.get_item(0)?)?
            || !same(&effects.get_item(1)?, &expected.get_item(1)?)?
        {
            return Ok(empty_tuple(py));
        }
        return attr(py, module, "DEPENDENCIES");
    }
    if !mechanics.contains("own-graveyard-return-choice")?
        || !target.is_none()
        || effects.len()? != 1
    {
        return Ok(empty_tuple(py));
    }
    let effect = effects.get_item(0)?;
    if is_marked(&effect, PAIRED_FIELD)? {
        if !effect.eq(return_effect(py, "paired", &py.None().into_bound(py))?)?
            || !exact_int(&get(&get(&effect, PAIRED_FIELD)?, "schema_version")?, 1)?
        {
            return Ok(empty_tuple(py));
        }
        return attr(py, RULES, "PAIRED_RETURN_CAPABILITIES");
    }
    let selection = match validate_return(&effect, &py.None().into_bound(py), false) {
        Ok(result) => result,
        Err(error)
            if error.is_instance_of::<PyTypeError>(py)
                || error.is_instance_of::<PyValueError>(py) =>
        {
            return Ok(empty_tuple(py));
        }
        Err(error) => return Err(error),
    };
    if any_option(
        &selection,
        &["committed_creature_return", "returns_after_group_sacrifice"],
    )? {
        return Ok(empty_tuple(py));
    }
    if native_return_option(&selection, "different_name_permanents")? {
        return attr(py, RULES, "DIFFERENT_NAME_RETURN_CAPABILITIES");
    }
    let mut deps = vec![attr(py, RULES, "CAPABILITY")?];
    if !selection.getattr("alternate_subtype")?.is_none() {
        deps.push(attr(py, RULES, "QUALIFIED_CHOICE_CAPABILITY")?);
        deps.push(string(py, "zone.draw.library_to_hand"));
    }
    if native_return_option(&selection, "mandatory_creature_battlefield_return")? {
        deps.extend([
            attr(py, RULES, "BOUNDED_BATTLEFIELD_RETURN_CAPABILITY")?,
            string(py, "zone.move.fixed_public_set"),
            string(py, "attachment.aura.typed_restriction"),
            string(py, "zone.change.destination_replacement"),
        ]);
        return tuple(py, &deps);
    }
    let variants = [
        (
            "defending_nonland",
            "DEFENDING_NONLAND_RETURN_CAPABILITY",
            Some("continuous.resolution.fixed_characteristics_until_end_of_turn"),
        ),
        (
            "returns_tapped_land",
            "TAPPED_LAND_RETURN_CAPABILITY",
            Some("zone.move.fixed_public_set"),
        ),
        (
            "artifact_creature_return",
            "ARTIFACT_CREATURE_RETURN_CAPABILITY",
            None,
        ),
        (
            "combined_mana_value_return",
            "COMBINED_MANA_VALUE_RETURN_CAPABILITY",
            None,
        ),
        (
            "bounded_battlefield_return",
            "BOUNDED_BATTLEFIELD_RETURN_CAPABILITY",
            None,
        ),
        ("greatest_power", "GREATEST_POWER_CAPABILITY", None),
    ];
    for (flag, cap_name, additional) in variants {
        if native_return_option(&selection, flag)? {
            deps.push(attr(py, RULES, cap_name)?);
            if let Some(cap) = additional {
                deps.push(string(py, cap));
            }
            return tuple(py, &deps);
        }
    }
    if !selection.getattr("excluded_creature_subtype")?.is_none() {
        deps.push(attr(py, RULES, "QUALIFIED_CHOICE_CAPABILITY")?);
    }
    tuple(py, &deps)
}

fn has_event_zone(program: &Value<'_>, event: &str, zone: &str) -> PyResult<bool> {
    Ok(program.getattr("event")?.eq(event)? && program.getattr("active_zone")?.eq(zone)?)
}

fn only_leaf(program: &Value<'_>, value: &Value<'_>) -> PyResult<bool> {
    let effects = program.getattr("effects")?;
    Ok(effects.len()? == 1
        && effects.get_item(0)?.eq(value)?
        && !truth(&program.getattr("handlers")?)?)
}

fn each_graveyard_program_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let effects = program.getattr("effects")?;
    let handlers = program.getattr("handlers")?;
    let all = call(
        py,
        "quorune.rules.effect_shape_walkers",
        "nested_effects",
        ((&effects, &handlers),),
        None,
    )?;
    let mut marked = false;
    for value in all.try_iter()? {
        if uses_public_return_stage(&value?)? {
            marked = true;
            break;
        }
    }
    if !marked {
        return Ok(empty_tuple(py));
    }
    let required = all_graveyard_spell_dependencies(
        &effects,
        &program.getattr("target_schema")?,
        &program.getattr("coverage")?,
    )?;
    if !truth(&required)?
        || !has_event_zone(program, "resolve", "stack")?
        || truth(&handlers)?
        || !program.getattr("cost_schema")?.is_none()
    {
        return Err(error(
            "Graveyard selection requires its whole resolving spell and both companion stages",
        ));
    }
    if public_return_single(&effects.get_item(1)?)?
        && (!truth(
            &program
                .getattr("ability_id")?
                .call_method1("startswith", ("spell:",))?,
        )? || !program.getattr("event_condition")?.is_none()
            || !program.getattr("trigger_limit")?.is_none())
    {
        return Err(error(
            "Single graveyard return requires its own ordinary untargeted spell frame",
        ));
    }
    Ok(required)
}

fn require_entry_mill_then_return(program: &Value<'_>, choice: &Value<'_>) -> PyResult<()> {
    let effects = program.getattr("effects")?;
    if !has_event_zone(program, "permanent.enter.self", "battlefield")?
        || !program
            .getattr("ability_id")?
            .call_method1("startswith", ("trigger:",))?
            .is_truthy()?
        || !program.getattr("event_condition")?.is_none()
        || !program.getattr("trigger_limit")?.is_none()
        || !program.getattr("target_schema")?.is_none()
        || !program.getattr("cost_schema")?.is_none()
        || truth(&program.getattr("handlers")?)?
        || effects.len()? != 2
        || !effects.get_item(1)?.eq(choice)?
    {
        return Err(error(
            "Artifact creature return requires the original untargeted entry trigger",
        ));
    }
    let mill = effects.get_item(0)?;
    if !map(&mill)?
        || !exact_fields(&mill, &["op", "player", "count"])?
        || !get(&mill, "op")?.eq("mill")?
        || !get(&mill, "player")?.eq("$controller")?
        || !exact_int(&get(&mill, "count")?, 3)?
    {
        return Err(error(
            "Artifact creature return requires its controller to mill three first",
        ));
    }
    Ok(())
}

fn require_surveil_then_land_return(program: &Value<'_>) -> PyResult<()> {
    let py = program.py();
    if !has_event_zone(program, "damage.dealt", "battlefield")?
        || truth(&program.getattr("handlers")?)?
        || !program.getattr("target_schema")?.is_none()
        || !call(
            py,
            IMMUTABLE,
            "thaw_value",
            (program.getattr("event_condition")?,),
            None,
        )?
        .eq(call(
            py,
            "quorune.compiler.fixed_public_action_event_bindings",
            "fixed_source_combat_damage_recipient_condition",
            ("battle",),
            None,
        )?)?
        || !call(
            py,
            IMMUTABLE,
            "thaw_value",
            (program.getattr("effects")?,),
            None,
        )?
        .eq(PyList::new(
            py,
            [
                fields!(py, "op" => "surveil", "player" => "$controller", "count" => 1).into_any(),
                return_effect(py, "land", &py.None().into_bound(py))?,
            ],
        )?)?
    {
        return Err(error(
            "Tapped land return requires the original untargeted combat damage and Surveil sequence",
        ));
    }
    Ok(())
}

fn optional_attr<'py>(value: &Value<'py>, key: &str) -> PyResult<Value<'py>> {
    call(
        value.py(),
        "builtins",
        "getattr",
        (value, key, value.py().None()),
        None,
    )
}

fn program_deps_walk<'py>(
    program: &Value<'py>,
    value: &Value<'py>,
    output: &Bound<'py, PySet>,
) -> PyResult<()> {
    let py = program.py();
    let _depth = RecursiveCall::enter(py, c" while inspecting graveyard return scope")?;
    if map(value)? {
        let effects = tuple(py, &[value.clone()])?;
        let mechanics = program.getattr("coverage")?;
        if value.contains("opponent_hand_return")? {
            if get(value, "opponent_hand_return")?.eq("target_creature_card")? {
                let required = call(
                    py,
                    "quorune.rules.modal_zone_choices",
                    "target_return_dependencies",
                    (program, value),
                    None,
                )?;
                for cap in required.try_iter()? {
                    output.add(cap?)?;
                }
                return Ok(());
            }
            let sequence = program.getattr("effects")?;
            let required = return_node_dependencies(
                &sequence,
                &program.getattr("target_schema")?,
                &mechanics,
            )?;
            if !truth(&required)?
                || sequence.len()? != 2
                || !sequence.get_item(1)?.eq(value)?
                || truth(&program.getattr("handlers")?)?
                || !has_event_zone(program, "permanent.enter.self", "battlefield")?
            {
                return Err(error(
                    "Opponent return requires the original targeted entry sequence",
                ));
            }
            for cap in required.try_iter()? {
                output.add(cap?)?;
            }
            return Ok(());
        }
        if is_marked(value, PAIRED_FIELD)? {
            let required =
                return_node_dependencies(&effects, &program.getattr("target_schema")?, &mechanics)?;
            if !truth(&required)?
                || !has_event_zone(program, "step.begin", "battlefield")?
                || !only_leaf(program, value)?
                || !truth(&call(
                    py,
                    "quorune.controller_creature_keyword_absence",
                    "is_controller_end_step_schedule",
                    (program.getattr("event_condition")?,),
                    None,
                )?)?
            {
                return Err(error(
                    "Paired graveyard return requires its original controller end-step choice",
                ));
            }
            for cap in required.try_iter()? {
                output.add(cap?)?;
            }
            return Ok(());
        }
        if get(value, "op")?.eq(OPERATION)? {
            for (recipe, cap) in [
                (
                    "COMMITTED_GRAVEYARD_RETURN_RECIPE",
                    "COMMITTED_GRAVEYARD_RETURN_CAPABILITY",
                ),
                (
                    "GROUPED_SACRIFICE_RETURN_RECIPE",
                    "GROUPED_SACRIFICE_RETURN_CAPABILITY",
                ),
                (
                    "GROUPED_SACRIFICE_HAND_RECIPE",
                    "GROUPED_SACRIFICE_HAND_CAPABILITY",
                ),
            ] {
                if same(value, &attr(py, RULES, recipe)?)? {
                    let capability = attr(py, RULES, cap)?;
                    let price = call(
                        py,
                        "quorune.rules.any_number_sacrifice",
                        "any_number_sacrifice_runtime_dependencies",
                        (program,),
                        None,
                    )?;
                    if !price.contains(&capability)? {
                        return Err(error(
                            "Committed graveyard return lost its sacrifice authority",
                        ));
                    }
                    output.add(attr(py, RULES, "CAPABILITY")?)?;
                    output.add(capability)?;
                    return Ok(());
                }
            }
            let required =
                return_node_dependencies(&effects, &py.None().into_bound(py), &mechanics)?;
            if required.contains(attr(py, RULES, "DEFENDING_NONLAND_RETURN_CAPABILITY")?)?
                && (!has_event_zone(program, "creature.attacks", "battlefield")?
                    || !program.getattr("event_condition")?.eq(
                        fields!(py, "field" => "card", "op" => "eq", "value" => "$source.ref"),
                    )?
                    || !program.getattr("target_schema")?.is_none()
                    || !optional_attr(program, "cost_schema")?.is_none()
                    || !only_leaf(program, value)?)
            {
                return Err(error(
                    "Defending return requires its original source attack",
                ));
            }
            if !truth(&required)?
                || (!program.getattr("target_schema")?.is_none()
                    && (required.contains(attr(
                        py,
                        RULES,
                        "BOUNDED_BATTLEFIELD_RETURN_CAPABILITY",
                    )?)? || required.contains(attr(
                        py,
                        RULES,
                        "COMBINED_MANA_VALUE_RETURN_CAPABILITY",
                    )?)?))
            {
                return Err(error("Graveyard choice lacks a closed owned instruction"));
            }
            if required.contains(attr(py, RULES, "TAPPED_LAND_RETURN_CAPABILITY")?)? {
                require_surveil_then_land_return(program)?;
            }
            if required.contains(attr(py, RULES, "ARTIFACT_CREATURE_RETURN_CAPABILITY")?)? {
                require_entry_mill_then_return(program, value)?;
                output.add("zone.mill.fixed")?;
                output.add("resolution.effect_sequence.fixed_clauses")?;
                output.add("trigger.event.normalized_zone_change")?;
                output.add("trigger.placement.apnap")?;
            }
            if required.contains(attr(py, RULES, "DIFFERENT_NAME_RETURN_CAPABILITY")?)?
                && (!has_event_zone(program, "resolve", "stack")?
                    || !truth(
                        &program
                            .getattr("ability_id")?
                            .call_method1("startswith", ("spell:",))?,
                    )?
                    || !only_leaf(program, value)?
                    || !program.getattr("target_schema")?.is_none()
                    || !program.getattr("event_condition")?.is_none()
                    || !program.getattr("cost_schema")?.is_none()
                    || !program.getattr("trigger_limit")?.is_none())
            {
                return Err(error(
                    "Different-name permanent return requires one untargeted resolving spell instruction",
                ));
            }
            for cap in required.try_iter()? {
                output.add(cap?)?;
            }
            return Ok(());
        }
        for child in value.call_method0("values")?.try_iter()? {
            program_deps_walk(program, &child?, output)?;
        }
    } else if sequence(value) {
        for child in value.try_iter()? {
            program_deps_walk(program, &child?, output)?;
        }
    }
    Ok(())
}

fn all_program_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
    let py = program.py();
    let opponent = call(
        py,
        "quorune.rules.opponent_graveyard_trigger_return",
        "opponent_graveyard_return_program_dependencies",
        (program,),
        None,
    )?;
    if truth(&opponent)? {
        return Ok(opponent);
    }
    let each = each_graveyard_program_dependencies(program)?;
    if truth(&each)? {
        return Ok(each);
    }
    let deps = PySet::empty(py)?;
    program_deps_walk(
        program,
        &tuple(
            py,
            &[program.getattr("effects")?, program.getattr("handlers")?],
        )?,
        &deps,
    )?;
    let defending = attr(py, RULES, "DEFENDING_NONLAND_RETURN_CAPABILITY")?;
    let artifact_return = attr(py, RULES, "ARTIFACT_CREATURE_RETURN_CAPABILITY")?;
    if program
        .getattr("capability_dependencies")?
        .contains(&artifact_return)?
        && !deps.contains(artifact_return)?
    {
        return Err(error(
            "Artifact creature return authority requires its ordered mill and return",
        ));
    }
    if program
        .getattr("capability_dependencies")?
        .contains(&defending)?
        && !deps.contains(defending)?
    {
        return Err(error(
            "Defending return authority requires its original nonland choice",
        ));
    }
    Ok(PyTuple::new(py, values(&call(py, "builtins", "sorted", (deps,), None)?)?)?.into_any())
}

#[pyclass]
pub(crate) struct GraveyardReturnRules;

#[pymethods]
impl GraveyardReturnRules {
    #[staticmethod]
    fn player_exile_type(text: &str) -> Option<&'static str> {
        let kind = text
            .strip_prefix("target player exiles all ")?
            .strip_suffix(" cards from their graveyard.")?;
        ["land", "creature", "artifact", "enchantment"]
            .into_iter()
            .find(|entry| *entry == kind)
    }

    #[staticmethod]
    fn player_exile_query<'py>(py: Python<'py>, kind: &str) -> PyResult<Value<'py>> {
        if !matches!(kind, "land" | "creature" | "artifact" | "enchantment") {
            return Err(error("Unknown public graveyard card type"));
        }
        call(
            py,
            "quorune.object_predicate",
            "ObjectQuerySpec",
            (),
            Some(&fields!(py,
                "zones" => ("graveyard",), "types_all" => (kind,), "token" => false
            )),
        )
    }

    #[staticmethod]
    fn same_turn_graveyard_target_policy(profile: &str) -> Option<(bool, usize)> {
        match profile {
            "permanent_tapped" => Some((true, 2)),
            "creature" => Some((false, 4)),
            _ => None,
        }
    }

    #[staticmethod]
    fn public_return_effect<'py>(py: Python<'py>, single: bool) -> PyResult<Value<'py>> {
        make_public_return_choice(&string(py, "$controller"), single)
    }
    #[staticmethod]
    fn is_each_graveyard_return(effect: &Value<'_>) -> PyResult<bool> {
        is_marked(effect, RETURN_VERSION_FIELD)
    }
    #[staticmethod]
    fn uses_each_graveyard_return_stage(effect: &Value<'_>) -> PyResult<bool> {
        uses_public_return_stage(effect)
    }
    #[staticmethod]
    fn is_paired_graveyard_return(effect: &Value<'_>) -> PyResult<bool> {
        is_marked(effect, PAIRED_FIELD)
    }
    #[staticmethod]
    fn chosen_zone_move<'py>(
        cards: &Value<'py>,
        source: &Value<'py>,
        variant: &str,
    ) -> PyResult<Value<'py>> {
        make_chosen_move(cards, source, variant)
    }
    #[staticmethod]
    fn return_effect<'py>(
        py: Python<'py>,
        variant: &str,
        count: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        return_effect(py, variant, count)
    }
    #[staticmethod]
    fn validate_selection(selection: &Value<'_>) -> PyResult<()> {
        validate_selection(selection)
    }
    #[staticmethod]
    fn selection_has_feature(selection: &Value<'_>, name: &str) -> PyResult<bool> {
        native_return_option(selection, name)
    }
    #[staticmethod]
    fn selection_to_dict<'py>(selection: &Value<'py>) -> PyResult<Value<'py>> {
        selection_to_dict(selection)
    }
    #[staticmethod]
    fn selection_from_dict<'py>(class: &Value<'py>, value: &Value<'py>) -> PyResult<Value<'py>> {
        selection_from_dict(class, value)
    }
    #[staticmethod]
    fn selection_query<'py>(selection: &Value<'py>) -> PyResult<Value<'py>> {
        selection_query(selection)
    }
    #[staticmethod]
    fn selection_matches(selection: &Value<'_>, row: &Value<'_>) -> PyResult<bool> {
        let py = selection.py();
        let excluded = selection.getattr("excluded_object_ids")?;
        let subtype = selection.getattr("excluded_creature_subtype")?;
        let alternate = selection.getattr("alternate_subtype")?;
        if !alternate.is_none()
            && !row.getattr("types")?.contains("land")?
            && !row.getattr("subtypes")?.contains(alternate)?
        {
            return Ok(false);
        }
        Ok(truth(&call(
            py,
            "quorune.object_query",
            "object_matches_query",
            (row, selection_query(selection)?),
            None,
        )?)? && (!truth(&excluded)? || !excluded.contains(row.getattr("object_id")?)?)
            && (subtype.is_none()
                || row.getattr("types")?.contains("planeswalker")?
                || !row.getattr("subtypes")?.contains(subtype)?))
    }
    #[staticmethod]
    fn selection_public_set<'py>(selection: &Value<'py>) -> PyResult<Value<'py>> {
        selection_public_set(selection)
    }
    #[staticmethod]
    fn uses_different_name_graveyard_return(effect: &Value<'_>) -> PyResult<bool> {
        let selection = get(effect, "selection")?;
        Ok(get(effect, "op")?.eq(OPERATION)?
            && map(&selection)?
            && matches_version(
                &get(&selection, "schema_version")?,
                "DIFFERENT_NAME_SELECTION_VERSION",
            )?
            && !selection.contains("committed_count")?)
    }
    #[staticmethod]
    fn defending_nonland_chooser_is_current(
        actor: &Value<'_>,
        owner: &Value<'_>,
        defender: &Value<'_>,
        active_seats: &Value<'_>,
    ) -> PyResult<bool> {
        valid_defending_chooser(actor, owner, defender, active_seats)
    }
    #[staticmethod]
    fn validate_return_choice<'py>(
        effect: &Value<'py>,
        actor: &Value<'py>,
        continuation: bool,
    ) -> PyResult<Value<'py>> {
        validate_return(effect, actor, continuation)
    }
    #[staticmethod]
    fn graveyard_return_candidates<'py>(
        host: &Value<'py>,
        actor: &Value<'py>,
        effect: &Value<'py>,
        stack_item: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        let py = host.py();
        let selection = validate_return(effect, actor, effect.contains("_choice_actor")?)?;
        let grouped = native_return_option(&selection, "returns_after_group_sacrifice")?;
        if grouped || native_return_option(&selection, "committed_creature_return")? {
            let program = if stack_item.is_none() {
                py.None().into_bound(py)
            } else {
                host.getattr("semantics")?
                    .call_method1("get", (stack_item.getattr("semantic_key")?,))?
            };
            let capability = attr(
                py,
                RULES,
                if native_return_option(&selection, "returns_to_hand_after_group_sacrifice")? {
                    "GROUPED_SACRIFICE_HAND_CAPABILITY"
                } else if grouped {
                    "GROUPED_SACRIFICE_RETURN_CAPABILITY"
                } else {
                    "COMMITTED_GRAVEYARD_RETURN_CAPABILITY"
                },
            )?;
            let spell_kinds = ("spell", "spell_copy").into_pyobject(py)?;
            if stack_item.is_none()
                || !spell_kinds.contains(stack_item.getattr("kind")?)?
                || !stack_item.getattr("controller")?.eq(actor)?
                || truth(&stack_item.getattr("targets")?)?
                || !get(&stack_item.getattr("context")?, "currently_resolving")?
                    .is(&PyBool::new(py, true))
                || program.is_none()
                || !program
                    .getattr("capability_dependencies")?
                    .contains(capability)?
                || (grouped && !truth(&selection.getattr("excluded_object_ids")?)?)
                || !truth(&host.call_method1("semantic_program_is_current_trusted", (program,))?)?
            {
                return Err(error(
                    "Committed graveyard return requires its original resolving sacrifice spell",
                ));
            }
        }
        let rows = if !selection.getattr("excluded_creature_subtype")?.is_none()
            || !selection.getattr("alternate_subtype")?.is_none()
            || grouped
        {
            let mut prepared = Vec::new();
            for row in host
                .call_method1("public_zone_move_object_rows", (actor,))?
                .try_iter()?
            {
                let row = row?;
                if truth(&selection.call_method1("matches", (&row,))?)? {
                    prepared.push(row);
                }
            }
            tuple(py, &prepared)?
        } else {
            py.None().into_bound(py)
        };
        let owner = if native_return_option(&selection, "defending_nonland")? {
            get(effect, "graveyard_owner")?
        } else {
            actor.clone()
        };
        let kwargs = fields!(py, "actor" => owner, "spec" => selection_public_set(&selection)?, "object_rows" => rows);
        let snapshot = call(
            py,
            ZONE,
            "snapshot_public_zone_move_set",
            (host,),
            Some(&kwargs),
        )?;
        let state_cards = host.getattr("state")?.getattr("cards")?;
        let mut refs = Vec::new();
        for row in snapshot.getattr("objects")?.try_iter()? {
            let row = row?;
            if truth(
                &state_cards
                    .get_item(row.getattr("object_id")?)?
                    .getattr("is_card_object")?,
            )? {
                refs.push(row.getattr("ref")?);
            }
        }
        tuple(py, &refs)
    }
    #[staticmethod]
    fn node_dependencies<'py>(
        effects: &Value<'py>,
        target: &Value<'py>,
        mechanics: &Value<'py>,
    ) -> PyResult<Value<'py>> {
        return_node_dependencies(effects, target, mechanics)
    }
    #[staticmethod]
    fn each_graveyard_program_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        each_graveyard_program_dependencies(program)
    }
    #[staticmethod]
    fn program_dependencies<'py>(program: &Value<'py>) -> PyResult<Value<'py>> {
        all_program_dependencies(program)
    }
}
