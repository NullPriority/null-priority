//! Bind reviewed printed headings to exact source spans and lowered ability hosts.

use std::collections::BTreeSet;

use _np_rules_native::game::artifacts::{AbilityDefinition, AbilityKind, ModeId, Operation};
use serde_json::Value;

use super::input::{AbilityIR, CardProgram, CardRecord};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum HeadingHostKind {
    Triggered,
    Activated,
    Continuous,
    QualifiedContinuous,
    CastCost,
    CastStaticRule,
    DamageRule,
    Entry,
    StatDefinition,
    Equip { catalog_key: &'static str },
    QualifiedContinuousWithActivatedCompanion { companion_key: &'static str },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct PrintedHeadingBinding {
    pub(super) oracle_id: &'static str,
    pub(super) host_key: &'static str,
    pub(super) face: &'static str,
    pub(super) line: u32,
    pub(super) label: &'static str,
    pub(super) host_kind: HeadingHostKind,
}

/// Audited line-bound printed heading tuples (115 rules across 105 cards):
/// 53 `line-trigger`, 20 clean `line-static`, 4 `line-static` Equip flavor words,
/// 17 `line-activation`, and 21 `line-compound` (11 cards; Toxicrene binds both
/// its outer `static:front:n2` host and its quoted activated mana grant).
/// Modal cards (17), Power-up/Learn/Vanishing (48), and Prepared (28) are
/// intentionally excluded from this table; Provoke (8) and Reinforce (8) are
/// reconciled via `reconcile_reinforce_and_provoke_keywords`.
pub(super) const PRINTED_HEADING_BINDINGS: &[PrintedHeadingBinding] = &[
    // --- line-trigger (53) ---
    PrintedHeadingBinding {
        oracle_id: "0192ba05-6144-4fec-a803-462ecdf64195",
        host_key: "0192ba05-6144-4fec-a803-462ecdf64195:trigger:front:n1",
        face: "front",
        line: 1,
        label: "phalanx commander",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "09ef446c-a13d-49d9-a94c-cd5f5a2d440b",
        host_key: "09ef446c-a13d-49d9-a94c-cd5f5a2d440b:trigger:front:n1",
        face: "front",
        line: 1,
        label: "avoidance",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "0f96c48f-aceb-4554-8b06-cca162151a64",
        host_key: "0f96c48f-aceb-4554-8b06-cca162151a64:trigger:front:n2",
        face: "front",
        line: 2,
        label: "keen sight",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "1f7e85cf-afee-4041-9436-1fb69b4ec292",
        host_key: "1f7e85cf-afee-4041-9436-1fb69b4ec292:trigger:front:n2",
        face: "front",
        line: 2,
        label: "sonic blaster",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "22f5f39d-0898-4c47-8fa8-7d97102d3229",
        host_key: "22f5f39d-0898-4c47-8fa8-7d97102d3229:trigger:front:n2",
        face: "front",
        line: 2,
        label: "blood chalice",
        host_kind: HeadingHostKind::Triggered,
    },
    // Held: T'Pring, Never Parted (29775eb6-f658-4839-a434-2fa063069f1c, "kal-if-fee")
    // upstream program omits the delayed "whenever a creature that fought this way dies
    // this turn, you draw a card" trigger (effect_nodes has only offer_optional_effect(fight)).
    PrintedHeadingBinding {
        oracle_id: "3778e06c-62c7-4b8f-90ff-b2fc2d2e213c",
        host_key: "3778e06c-62c7-4b8f-90ff-b2fc2d2e213c:trigger:front:n2",
        face: "front",
        line: 2,
        label: "team tardis",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "3966c94b-e597-4b3f-a4f5-001d52fff9fe",
        host_key: "3966c94b-e597-4b3f-a4f5-001d52fff9fe:trigger:front:n1",
        face: "front",
        line: 1,
        label: "seismic takedown",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "3b36df26-6a41-4714-95a8-fd02e2fc845f",
        host_key: "3b36df26-6a41-4714-95a8-fd02e2fc845f:trigger:front:n2",
        face: "front",
        line: 2,
        label: "crushing teeth",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "3d4c7f1a-deca-4bae-90c7-68d623da400e",
        host_key: "3d4c7f1a-deca-4bae-90c7-68d623da400e:trigger:front:n2",
        face: "front",
        line: 2,
        label: "vanguard species",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "3fdf064d-a5be-4925-87b1-3547997f0840",
        host_key: "3fdf064d-a5be-4925-87b1-3547997f0840:trigger:front:n2",
        face: "front",
        line: 2,
        label: "pheromone trail",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "44cbf70c-61cf-473e-901d-039956ced642",
        host_key: "44cbf70c-61cf-473e-901d-039956ced642:trigger:front:n2",
        face: "front",
        line: 2,
        label: "shiva's aid",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "48ae84e7-125d-4018-afc1-cd78448d1a13",
        host_key: "48ae84e7-125d-4018-afc1-cd78448d1a13:trigger:front:n1",
        face: "front",
        line: 1,
        label: "gust of wind",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "4a3a25ae-61f5-4bcd-ae3d-4b31feaa83d8",
        host_key: "4a3a25ae-61f5-4bcd-ae3d-4b31feaa83d8:trigger:front:n1",
        face: "front",
        line: 1,
        label: "inquisition agents",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "525f57df-7d4d-4089-9003-4b01005558dc",
        host_key: "525f57df-7d4d-4089-9003-4b01005558dc:trigger:front:n2",
        face: "front",
        line: 2,
        label: "particle beam",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "564dac59-97f7-4988-9f30-d82a891e29ef",
        host_key: "564dac59-97f7-4988-9f30-d82a891e29ef:trigger:front:n2",
        face: "front",
        line: 2,
        label: "vibro-shock gauntlets",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "61f09fcc-11cd-4999-a43a-54488b19861d",
        host_key: "61f09fcc-11cd-4999-a43a-54488b19861d:trigger:front:n1",
        face: "front",
        line: 1,
        label: "gathered swarm",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "6b7fb630-79eb-4337-a698-626e585a495f",
        host_key: "6b7fb630-79eb-4337-a698-626e585a495f:trigger:front:n2",
        face: "front",
        line: 2,
        label: "concealed position",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "6d24fc3e-eaa9-4ac8-b271-7dc83b812acf",
        host_key: "6d24fc3e-eaa9-4ac8-b271-7dc83b812acf:trigger:front:n2",
        face: "front",
        line: 2,
        label: "skyswarm",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "71ae0fab-eb3e-4226-9fcc-29186f98a569",
        host_key: "71ae0fab-eb3e-4226-9fcc-29186f98a569:trigger:front:n3",
        face: "front",
        line: 3,
        label: "treasure hunter",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "7cc4a635-8730-4018-a8fd-b29fb5479928",
        host_key: "7cc4a635-8730-4018-a8fd-b29fb5479928:trigger:front:n2",
        face: "front",
        line: 2,
        label: "the seven-fold chant",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "8896c74b-d466-4c25-94cf-82b5e2b1fdef",
        host_key: "8896c74b-d466-4c25-94cf-82b5e2b1fdef:trigger:front:n2",
        face: "front",
        line: 2,
        label: "angelo cannon",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "899415fd-4164-42a5-a0c7-eef1967c5ec5",
        host_key: "899415fd-4164-42a5-a0c7-eef1967c5ec5:trigger:front:n2",
        face: "front",
        line: 2,
        label: "flesh flayer",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "8be11473-6edf-4f45-b541-11858655fb5f",
        host_key: "8be11473-6edf-4f45-b541-11858655fb5f:trigger:front:n2",
        face: "front",
        line: 2,
        label: "skilled outrider",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "95d018f4-7f97-4b2c-abb4-cef69031caa1",
        host_key: "95d018f4-7f97-4b2c-abb4-cef69031caa1:trigger:front:n2",
        face: "front",
        line: 2,
        label: "exterminate!",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "9a63f950-2e8a-4617-896c-1d0af538dbc7",
        host_key: "9a63f950-2e8a-4617-896c-1d0af538dbc7:trigger:front:n2",
        face: "front",
        line: 2,
        label: "my will be done",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "9ad12c75-e97d-404a-bfa9-26ff1d0bb506",
        host_key: "9ad12c75-e97d-404a-bfa9-26ff1d0bb506:trigger:front:n1",
        face: "front",
        line: 1,
        label: "protection fighting style",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "9e96d12b-8381-4706-8089-3521aa2b5422",
        host_key: "9e96d12b-8381-4706-8089-3521aa2b5422:trigger:front:n1",
        face: "front",
        line: 1,
        label: "rage",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "adf59918-a021-4b4e-b672-d82be960726e",
        host_key: "adf59918-a021-4b4e-b672-d82be960726e:trigger:front:n1",
        face: "front",
        line: 1,
        label: "infesting spores",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "b3ff8da4-f2cc-41c3-8950-9cc531854b78",
        host_key: "b3ff8da4-f2cc-41c3-8950-9cc531854b78:trigger:front:n2",
        face: "front",
        line: 2,
        label: "dynastic advisor",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "b575fb16-c3c3-4cad-857f-122257a4b32f",
        host_key: "b575fb16-c3c3-4cad-857f-122257a4b32f:trigger:front:n2",
        face: "front",
        line: 2,
        label: "architect of deception",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "b6cc351e-6afd-4427-998d-e06e430cd0e6",
        host_key: "b6cc351e-6afd-4427-998d-e06e430cd0e6:trigger:front:n2",
        face: "front",
        line: 2,
        label: "natural recovery",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "b73bbdcc-e872-4da5-8d80-0fc9e52418bf",
        host_key: "b73bbdcc-e872-4da5-8d80-0fc9e52418bf:trigger:front:n1",
        face: "front",
        line: 1,
        label: "animate chains",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "bcad5b83-5513-4455-a9c9-716281505eaa",
        host_key: "bcad5b83-5513-4455-a9c9-716281505eaa:trigger:front:n2",
        face: "front",
        line: 2,
        label: "fabricator claw array",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "bd024849-3005-4509-ad83-65a9bcf956ac",
        host_key: "bd024849-3005-4509-ad83-65a9bcf956ac:trigger:front:n2",
        face: "front",
        line: 2,
        label: "rosarius",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "be1f0d72-14b5-41be-a37a-7abeb52ec0e5",
        host_key: "be1f0d72-14b5-41be-a37a-7abeb52ec0e5:trigger:front:n2",
        face: "front",
        line: 2,
        label: "natural shelter",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "c95d1558-09a4-4dbc-b08a-fe21b47bc5d2",
        host_key: "c95d1558-09a4-4dbc-b08a-fe21b47bc5d2:trigger:front:n1",
        face: "front",
        line: 1,
        label: "unbreakable skin",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "d16783a4-9980-451b-9af0-33866980bc8d",
        host_key: "d16783a4-9980-451b-9af0-33866980bc8d:trigger:front:n3",
        face: "front",
        line: 3,
        label: "eukrasia",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "d4d3cba8-562d-4208-ab0a-c82b4dd8e959",
        host_key: "d4d3cba8-562d-4208-ab0a-c82b4dd8e959:trigger:front:n3",
        face: "front",
        line: 3,
        label: "psychic defense",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "d6cba688-faff-4d9f-8148-37d389fa5fb3",
        host_key: "d6cba688-faff-4d9f-8148-37d389fa5fb3:trigger:front:n2",
        face: "front",
        line: 2,
        label: "raise",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "d94144b0-8967-4904-bb6b-44b0022d1f19",
        host_key: "d94144b0-8967-4904-bb6b-44b0022d1f19:trigger:front:n1",
        face: "front",
        line: 1,
        label: "stowage",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "dea9741a-3360-4a17-aeea-a854e2174d25",
        host_key: "dea9741a-3360-4a17-aeea-a854e2174d25:trigger:front:n2",
        face: "front",
        line: 2,
        label: "invasion beams",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e0bdfbb4-3060-4492-bd9b-0c47e719400a",
        host_key: "e0bdfbb4-3060-4492-bd9b-0c47e719400a:trigger:front:n1",
        face: "front",
        line: 1,
        label: "10,000 needles",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e2348e0e-eeca-47b5-9417-bf4470ec29bb",
        host_key: "e2348e0e-eeca-47b5-9417-bf4470ec29bb:trigger:front:n1",
        face: "front",
        line: 1,
        label: "rough divide",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e2ab0f84-8402-472d-be66-9661b85e08fc",
        host_key: "e2ab0f84-8402-472d-be66-9661b85e08fc:trigger:front:n2",
        face: "front",
        line: 2,
        label: "rapid-fire battle cannon",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e6acafdf-e3ad-4ac2-bb26-cec37c7ca115",
        host_key: "e6acafdf-e3ad-4ac2-bb26-cec37c7ca115:trigger:front:n1",
        face: "front",
        line: 1,
        label: "vicious mockery",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "e9dfab69-7618-4d90-8bb4-cf23581d1bad",
        host_key: "e9dfab69-7618-4d90-8bb4-cf23581d1bad:trigger:front:n1",
        face: "front",
        line: 1,
        label: "lord of chaos",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f09811d0-c5da-4061-aaa7-835ccee3b05a",
        host_key: "f09811d0-c5da-4061-aaa7-835ccee3b05a:trigger:front:n1",
        face: "front",
        line: 1,
        label: "rat tail",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f3a07ae4-b0f8-43e6-adba-217f220cc2d0",
        host_key: "f3a07ae4-b0f8-43e6-adba-217f220cc2d0:trigger:front:n2",
        face: "front",
        line: 2,
        label: "devourer of souls",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f50d2a5c-2408-4c09-81cd-55e2ca9b1ce1",
        host_key: "f50d2a5c-2408-4c09-81cd-55e2ca9b1ce1:trigger:front:n2",
        face: "front",
        line: 2,
        label: "toxic spores",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f96fcb37-5f17-4231-b1a2-64f5fe45730b",
        host_key: "f96fcb37-5f17-4231-b1a2-64f5fe45730b:trigger:front:n2",
        face: "front",
        line: 2,
        label: "hyperphase threshers",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "fb839b8c-a2b3-42fb-a7a2-8552b7656004",
        host_key: "fb839b8c-a2b3-42fb-a7a2-8552b7656004:trigger:front:n2",
        face: "front",
        line: 2,
        label: "bio-plasmic scream",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "fd03f20a-d365-48fb-8b2a-ad4b502a0045",
        host_key: "fd03f20a-d365-48fb-8b2a-ad4b502a0045:trigger:front:n2",
        face: "front",
        line: 2,
        label: "enmitic exterminator",
        host_kind: HeadingHostKind::Triggered,
    },
    // --- line-static clean (20) ---
    PrintedHeadingBinding {
        oracle_id: "00b50215-e832-417f-9c80-2bc3050b6ebb",
        host_key: "00b50215-e832-417f-9c80-2bc3050b6ebb:static:front:n2",
        face: "front",
        line: 2,
        label: "animal may-ham",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "12b8b4bf-ba85-419c-8005-1ec34b2b1deb",
        host_key: "12b8b4bf-ba85-419c-8005-1ec34b2b1deb:static:front:n2",
        face: "front",
        line: 2,
        label: "top of the food chain",
        host_kind: HeadingHostKind::StatDefinition,
    },
    PrintedHeadingBinding {
        oracle_id: "38684c31-e8c6-4825-8740-1a3d34b58b39",
        host_key: "38684c31-e8c6-4825-8740-1a3d34b58b39:static:front:n2",
        face: "front",
        line: 2,
        label: "fear gas",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "3beba02f-4d50-4a93-a13b-78d4595bfbfc",
        host_key: "3beba02f-4d50-4a93-a13b-78d4595bfbfc:static:front:n3",
        face: "front",
        line: 3,
        label: "immune",
        host_kind: HeadingHostKind::DamageRule,
    },
    PrintedHeadingBinding {
        oracle_id: "6f0d8900-8460-4b31-8b67-eb4e470c3317",
        host_key: "6f0d8900-8460-4b31-8b67-eb4e470c3317:static:front:n2",
        face: "front",
        line: 2,
        label: "the will of the hive mind",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "7388a797-d40d-4783-a281-d17bc159b856",
        host_key: "7388a797-d40d-4783-a281-d17bc159b856:static:front:n2",
        face: "front",
        line: 2,
        label: "elite troops",
        host_kind: HeadingHostKind::Entry,
    },
    PrintedHeadingBinding {
        oracle_id: "88f34d15-c338-40a7-b56c-c5b650847430",
        host_key: "88f34d15-c338-40a7-b56c-c5b650847430:static:front:n2",
        face: "front",
        line: 2,
        label: "intangibility",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "8e22495d-a921-4c91-ada3-79098851e5d4",
        host_key: "8e22495d-a921-4c91-ada3-79098851e5d4:static:front:n3",
        face: "front",
        line: 3,
        label: "flesh hooks",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "a26f3cbb-39b5-4688-92f7-26534613a9f3",
        host_key: "a26f3cbb-39b5-4688-92f7-26534613a9f3:static:front:n2",
        face: "front",
        line: 2,
        label: "chef's knife",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "ae5b9251-2e2d-4e12-b4b4-da051683f970",
        host_key: "ae5b9251-2e2d-4e12-b4b4-da051683f970:static:front:n2",
        face: "front",
        line: 2,
        label: "devastating charge",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "b3329240-c812-45ea-a7f8-4d79cd4ed515",
        host_key: "b3329240-c812-45ea-a7f8-4d79cd4ed515:static:front:n1",
        face: "front",
        line: 1,
        label: "multi-threat eliminator",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "b74c072d-77ac-460d-9d9c-75b25874f58b",
        host_key: "b74c072d-77ac-460d-9d9c-75b25874f58b:static:front:n2",
        face: "front",
        line: 2,
        label: "cosmic awareness",
        host_kind: HeadingHostKind::CastStaticRule,
    },
    PrintedHeadingBinding {
        oracle_id: "be2b9c6d-4ecb-49ec-b276-4aa93c5dfc00",
        host_key: "be2b9c6d-4ecb-49ec-b276-4aa93c5dfc00:static:front:n2",
        face: "front",
        line: 2,
        label: "venom blast",
        host_kind: HeadingHostKind::Entry,
    },
    PrintedHeadingBinding {
        oracle_id: "c40e8d52-d4cc-4502-8b51-a5612dbe1ada",
        host_key: "c40e8d52-d4cc-4502-8b51-a5612dbe1ada:static:front:n2",
        face: "front",
        line: 2,
        label: "command protocols",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "d3bdfb25-dfb2-4df4-b502-ef0909a39f86",
        host_key: "d3bdfb25-dfb2-4df4-b502-ef0909a39f86:static:front:n2",
        face: "front",
        line: 2,
        label: "jump",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "d772b16b-31db-48aa-8bb6-da32f45eebe4",
        host_key: "d772b16b-31db-48aa-8bb6-da32f45eebe4:static:front:n1",
        face: "front",
        line: 1,
        label: "proclamator hailer",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "e26f0fcd-d6d2-4e7b-82dd-711bc0b9dad3",
        host_key: "e26f0fcd-d6d2-4e7b-82dd-711bc0b9dad3:static:front:n1",
        face: "front",
        line: 1,
        label: "protector",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "e3a65df1-ba3a-4635-a321-8cab9a1f0740",
        host_key: "e3a65df1-ba3a-4635-a321-8cab9a1f0740:static:front:n3",
        face: "front",
        line: 3,
        label: "aegis of the emperor",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "ea912e4f-c734-4c7b-9e80-8961ca57cdd3",
        host_key: "ea912e4f-c734-4c7b-9e80-8961ca57cdd3:static:front:n1",
        face: "front",
        line: 1,
        label: "locus of slaanesh",
        host_kind: HeadingHostKind::CastCost,
    },
    PrintedHeadingBinding {
        oracle_id: "f4770345-f15e-4e31-b6ef-4c2608df9644",
        host_key: "f4770345-f15e-4e31-b6ef-4c2608df9644:static:front:n2",
        face: "front",
        line: 2,
        label: "unlock ability",
        host_kind: HeadingHostKind::Continuous,
    },
    // --- line-static equip flavor words (4) ---
    PrintedHeadingBinding {
        oracle_id: "97248734-6e99-42a2-8f11-f3337b25f8ab",
        host_key: "97248734-6e99-42a2-8f11-f3337b25f8ab:static:front:n3",
        face: "front",
        line: 3,
        label: "hagneia",
        host_kind: HeadingHostKind::Equip { catalog_key: "97248734-6e99-42a2-8f11-f3337b25f8ab:catalog:front:ability:ab3" },
    },
    PrintedHeadingBinding {
        oracle_id: "9b8b5812-73bd-453e-bdff-aad1fafa9226",
        host_key: "9b8b5812-73bd-453e-bdff-aad1fafa9226:static:front:n3",
        face: "front",
        line: 3,
        label: "murasame",
        host_kind: HeadingHostKind::Equip { catalog_key: "9b8b5812-73bd-453e-bdff-aad1fafa9226:catalog:front:ability:ab3" },
    },
    PrintedHeadingBinding {
        oracle_id: "a66c35fc-d5db-4cfd-9b85-d70b001d83d3",
        host_key: "a66c35fc-d5db-4cfd-9b85-d70b001d83d3:static:front:n4",
        face: "front",
        line: 4,
        label: "gae bolg",
        host_kind: HeadingHostKind::Equip { catalog_key: "a66c35fc-d5db-4cfd-9b85-d70b001d83d3:catalog:front:ability:ab4" },
    },
    PrintedHeadingBinding {
        oracle_id: "e7fff34e-9b80-4a67-a917-fd9efddb5a1f",
        host_key: "e7fff34e-9b80-4a67-a917-fd9efddb5a1f:static:front:n3",
        face: "front",
        line: 3,
        label: "machina",
        host_kind: HeadingHostKind::Equip { catalog_key: "e7fff34e-9b80-4a67-a917-fd9efddb5a1f:catalog:front:ability:ab3" },
    },
    // --- line-activation (17) ---
    PrintedHeadingBinding {
        oracle_id: "0fbe3805-b59b-47fc-ab21-f05a4aa4cfe0",
        host_key: "0fbe3805-b59b-47fc-ab21-f05a4aa4cfe0:ability:ab3",
        face: "front",
        line: 3,
        label: "the most important punch in history",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "32e5a4ac-69c7-4de0-8b9f-dd86682f2ffd",
        host_key: "32e5a4ac-69c7-4de0-8b9f-dd86682f2ffd:ability:ab1",
        face: "front",
        line: 1,
        label: "bigby's hand",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "36652a44-f5bd-4bc0-abfd-fa3688853dfd",
        host_key: "36652a44-f5bd-4bc0-abfd-fa3688853dfd:ability:ab1",
        face: "front",
        line: 1,
        label: "sleight of hand",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "3a7e3423-4df3-4e10-9861-ac2f403bc49d",
        host_key: "3a7e3423-4df3-4e10-9861-ac2f403bc49d:ability:ab1",
        face: "front",
        line: 1,
        label: "origami-fu",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "46c404c3-636a-4945-a61c-62f013a9c50f",
        host_key: "46c404c3-636a-4945-a61c-62f013a9c50f:ability:ab2",
        face: "front",
        line: 2,
        label: "leap of faith",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "483e0c6c-8131-486c-b482-cc3396c9786b",
        host_key: "483e0c6c-8131-486c-b482-cc3396c9786b:ability:ab3",
        face: "front",
        line: 3,
        label: "smear campaign",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "80312910-5d53-44f1-9982-e46dc7532abb",
        host_key: "80312910-5d53-44f1-9982-e46dc7532abb:ability:ab2",
        face: "front",
        line: 2,
        label: "i love squirrels!",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "83eb74df-1c77-48b0-83be-55d7aa4d3618",
        host_key: "83eb74df-1c77-48b0-83be-55d7aa4d3618:ability:ab2",
        face: "front",
        line: 2,
        label: "web support",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "92512acd-bf1e-4133-93cd-6c6af5affb95",
        host_key: "92512acd-bf1e-4133-93cd-6c6af5affb95:ability:ab1",
        face: "front",
        line: 1,
        label: "scorching ray",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "9833e3bd-6e7f-41b7-bf7e-ffb74ff17844",
        host_key: "9833e3bd-6e7f-41b7-bf7e-ffb74ff17844:ability:ab2",
        face: "front",
        line: 2,
        label: "atomic transmutation",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "9bc9f027-8a2a-4447-8458-66ed40cb5b0d",
        host_key: "9bc9f027-8a2a-4447-8458-66ed40cb5b0d:ability:ab1",
        face: "front",
        line: 1,
        label: "psychic blades",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "aed2d938-125d-49b4-93ac-202b7a37fcc2",
        host_key: "aed2d938-125d-49b4-93ac-202b7a37fcc2:ability:ab3",
        face: "front",
        line: 3,
        label: "blood drain",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "af566158-23b2-4f91-8d59-a58342a9f576",
        host_key: "af566158-23b2-4f91-8d59-a58342a9f576:ability:ab2",
        face: "front",
        line: 2,
        label: "ultimate sacrifice",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "d95cd013-6f32-4a8b-9c46-a28695eea4f1",
        host_key: "d95cd013-6f32-4a8b-9c46-a28695eea4f1:ability:ab2",
        face: "front",
        line: 2,
        label: "blind betrayal",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "daa47749-7a20-4e64-b476-a44eaeb4d844",
        host_key: "daa47749-7a20-4e64-b476-a44eaeb4d844:ability:ab1",
        face: "front",
        line: 1,
        label: "wind walk",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "e82daa7b-d9fd-48c4-b5b2-f3b1f6ef1a24",
        host_key: "e82daa7b-d9fd-48c4-b5b2-f3b1f6ef1a24:ability:ab1",
        face: "front",
        line: 1,
        label: "guardian protocols",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "f15bd5c0-99ff-42c6-8eed-48de6df81b61",
        host_key: "f15bd5c0-99ff-42c6-8eed-48de6df81b61:ability:ab2",
        face: "front",
        line: 2,
        label: "fateful bite",
        host_kind: HeadingHostKind::Activated,
    },
    // --- line-compound (21) ---
    PrintedHeadingBinding {
        oracle_id: "126aab4d-df6e-4840-8cdc-49e890b1557f",
        host_key: "126aab4d-df6e-4840-8cdc-49e890b1557f:static:front:n1",
        face: "front",
        line: 1,
        label: "leap strike",
        host_kind: HeadingHostKind::QualifiedContinuous,
    },
    PrintedHeadingBinding {
        oracle_id: "126aab4d-df6e-4840-8cdc-49e890b1557f",
        host_key: "126aab4d-df6e-4840-8cdc-49e890b1557f:ability:ab2",
        face: "front",
        line: 2,
        label: "rope dart",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "1389c9fa-fec2-4212-a7aa-6dfb318dc202",
        host_key: "1389c9fa-fec2-4212-a7aa-6dfb318dc202:ability:ab1",
        face: "front",
        line: 1,
        label: "share",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "1389c9fa-fec2-4212-a7aa-6dfb318dc202",
        host_key: "1389c9fa-fec2-4212-a7aa-6dfb318dc202:ability:ab2",
        face: "front",
        line: 2,
        label: "nosh",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "425fea06-76ec-4cd9-bd3b-750504fd7fd2",
        host_key: "425fea06-76ec-4cd9-bd3b-750504fd7fd2:trigger:front:n1",
        face: "front",
        line: 1,
        label: "phaeron",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "425fea06-76ec-4cd9-bd3b-750504fd7fd2",
        host_key: "425fea06-76ec-4cd9-bd3b-750504fd7fd2:trigger:front:n2",
        face: "front",
        line: 2,
        label: "grand strategist",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "86c9b01e-18a2-4616-8e04-5343f97d2efe",
        host_key: "86c9b01e-18a2-4616-8e04-5343f97d2efe:static:front:n2",
        face: "front",
        line: 2,
        label: "unearthly power",
        host_kind: HeadingHostKind::CastCost,
    },
    PrintedHeadingBinding {
        oracle_id: "86c9b01e-18a2-4616-8e04-5343f97d2efe",
        host_key: "86c9b01e-18a2-4616-8e04-5343f97d2efe:trigger:front:n3",
        face: "front",
        line: 3,
        label: "blade of magnus",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "9439d6eb-4c10-451d-85c4-3752611c671c",
        host_key: "9439d6eb-4c10-451d-85c4-3752611c671c:static:front:n2",
        face: "front",
        line: 2,
        label: "unquestionable wisdom",
        host_kind: HeadingHostKind::Continuous,
    },
    PrintedHeadingBinding {
        oracle_id: "9439d6eb-4c10-451d-85c4-3752611c671c",
        host_key: "9439d6eb-4c10-451d-85c4-3752611c671c:ability:ab3",
        face: "front",
        line: 3,
        label: "hunt for heresy",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "c00074ec-5b31-44d3-b69b-e2bf6f6a2477",
        host_key: "c00074ec-5b31-44d3-b69b-e2bf6f6a2477:trigger:front:n1",
        face: "front",
        line: 1,
        label: "leading from the front",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "c00074ec-5b31-44d3-b69b-e2bf6f6a2477",
        host_key: "c00074ec-5b31-44d3-b69b-e2bf6f6a2477:ability:ab2",
        face: "front",
        line: 2,
        label: "summary execution",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "c6284597-1983-4a21-a461-724135220e0d",
        host_key: "c6284597-1983-4a21-a461-724135220e0d:ability:ab1",
        face: "front",
        line: 1,
        label: "brontosaurus",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "c6284597-1983-4a21-a461-724135220e0d",
        host_key: "c6284597-1983-4a21-a461-724135220e0d:ability:ab2",
        face: "front",
        line: 2,
        label: "tyrannosaurus rex",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "e0a9a7a2-c996-4e3e-817d-9283be690c39",
        host_key: "e0a9a7a2-c996-4e3e-817d-9283be690c39:ability:ab1",
        face: "front",
        line: 1,
        label: "yes",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "e0a9a7a2-c996-4e3e-817d-9283be690c39",
        host_key: "e0a9a7a2-c996-4e3e-817d-9283be690c39:ability:ab2",
        face: "front",
        line: 2,
        label: "no",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "f6479f7e-01f4-49f1-a444-04bf38934f6b",
        host_key: "f6479f7e-01f4-49f1-a444-04bf38934f6b:trigger:front:n2",
        face: "front",
        line: 2,
        label: "master tactician",
        host_kind: HeadingHostKind::Triggered,
    },
    PrintedHeadingBinding {
        oracle_id: "f6479f7e-01f4-49f1-a444-04bf38934f6b",
        host_key: "f6479f7e-01f4-49f1-a444-04bf38934f6b:ability:ab3",
        face: "front",
        line: 3,
        label: "chapter master",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "fbfe98f0-110b-4d4b-9240-2767b08acf68",
        host_key: "fbfe98f0-110b-4d4b-9240-2767b08acf68:static:front:n2",
        face: "front",
        line: 2,
        label: "hypertoxic miasma",
        host_kind: HeadingHostKind::QualifiedContinuousWithActivatedCompanion { companion_key: "fbfe98f0-110b-4d4b-9240-2767b08acf68:ability:granted:front:n2:quote:1" },
    },
    PrintedHeadingBinding {
        oracle_id: "fe7cc414-42d0-4dad-8516-7a0be0860a67",
        host_key: "fe7cc414-42d0-4dad-8516-7a0be0860a67:ability:ab2",
        face: "front",
        line: 2,
        label: "mental organism",
        host_kind: HeadingHostKind::Activated,
    },
    PrintedHeadingBinding {
        oracle_id: "fe7cc414-42d0-4dad-8516-7a0be0860a67",
        host_key: "fe7cc414-42d0-4dad-8516-7a0be0860a67:static:front:n3",
        face: "front",
        line: 3,
        label: "designed only for killing",
        host_kind: HeadingHostKind::Continuous,
    },
];

pub(super) fn resolved_heading_face_id<'a>(
    record: &CardRecord,
    program: &'a CardProgram,
    src: &'a AbilityIR,
) -> Option<&'a str> {
    if let Some(fid) = src.resolved_face_id() {
        return program
            .faces
            .iter()
            .any(|face| face.face_id == fid)
            .then_some(fid);
    }
    if record.faces.is_empty() && program.faces.len() == 1 {
        Some(program.faces[0].face_id.as_str())
    } else {
        None
    }
}

pub(super) fn heading_face_oracle_text<'a>(
    record: &'a CardRecord,
    face_id: &str,
    primary_face_id: &str,
) -> Option<&'a str> {
    if !record.faces.is_empty() {
        record
            .faces
            .iter()
            .find(|face| face.face_id == face_id)
            .map(|face| face.oracle_text.as_str())
    } else if face_id == primary_face_id {
        Some(record.oracle_text.as_str())
    } else {
        None
    }
}

/// Strict anchored em-dash heading matcher:
/// `^[ \t]*<label>[ \t]+\u{2014}[ \t]+\S`.
/// Rejects ASCII `-` / en-dash `\u{2013}` delimiters, missing delimiter whitespace,
/// quoted/parenthetical prefixes, and empty bodies while preserving internal hyphens
/// inside labels (e.g., `bio-plasmic scream`, `origami-fu`, `kal-if-fee`).
pub(super) fn printed_heading_line_matches(
    face_text: &str,
    line_no: u32,
    label: &str,
    require_equip_body: bool,
) -> bool {
    let Some(idx) = line_no.checked_sub(1) else {
        return false;
    };
    let Some(line) = face_text.lines().nth(idx as usize) else {
        return false;
    };
    let trimmed = line.trim_start();
    let Some(prefix) = trimmed.get(..label.len()) else {
        return false;
    };
    if !prefix.eq_ignore_ascii_case(label) {
        return false;
    }
    let Some(after_label) = trimmed.get(label.len()..) else {
        return false;
    };
    let after_ws = after_label.trim_start_matches(|c: char| c == ' ' || c == '\t');
    if after_ws.len() == after_label.len() {
        return false;
    }
    let Some(after_dash) = after_ws.strip_prefix('\u{2014}') else {
        return false;
    };
    let body = after_dash.trim_start_matches(|c: char| c == ' ' || c == '\t');
    if body.len() == after_dash.len() || body.trim().is_empty() {
        return false;
    }
    if require_equip_body && !body.starts_with("Equip {") {
        return false;
    }
    true
}

fn ability_kind_matches_heading(kind: &AbilityKind, expected: HeadingHostKind) -> bool {
    match expected {
        HeadingHostKind::Triggered => matches!(kind, AbilityKind::Triggered { .. }),
        HeadingHostKind::Activated => matches!(kind, AbilityKind::Activated { .. }),
        HeadingHostKind::Continuous => matches!(kind, AbilityKind::Continuous { .. }),
        HeadingHostKind::QualifiedContinuous => {
            matches!(kind, AbilityKind::QualifiedContinuous { .. })
        }
        HeadingHostKind::CastCost => matches!(kind, AbilityKind::CastCost { .. }),
        HeadingHostKind::CastStaticRule => matches!(kind, AbilityKind::CastStaticRule { .. }),
        HeadingHostKind::DamageRule => matches!(kind, AbilityKind::DamageRule { .. }),
        HeadingHostKind::Entry => matches!(kind, AbilityKind::Entry { .. }),
        HeadingHostKind::StatDefinition => matches!(kind, AbilityKind::StatDefinition { .. }),
        HeadingHostKind::Equip { .. }
        | HeadingHostKind::QualifiedContinuousWithActivatedCompanion { .. } => false,
    }
}

/// Strict evidence-gated printed-heading binder for the 105 audited ordinary line-based
/// keyword candidates. Inserts a label into `actual_keywords` only when:
/// 1. `record.oracle_id` and `expected_keywords` match an audited binding tuple,
/// 2. the exact face/line matches `^<label>[ \t]+\u{2014}[ \t]+\S` (and `Equip {` for Equip),
/// 3. a unique source `AbilityIR` matches exact non-empty `src.key`, face, and `source_line`, AND
/// 4. the corresponding lowered host ability (plus Equip catalog `AttachSource` or Toxicrene's
///    quoted activated mana grant) is present with the exact required `AbilityKind`.
pub(super) fn reconcile_printed_heading_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    for binding in PRINTED_HEADING_BINDINGS {
        if binding.oracle_id != record.oracle_id || !expected_keywords.contains(binding.label) {
            continue;
        }
        let Some(face_text) = heading_face_oracle_text(record, binding.face, primary_face_id)
        else {
            continue;
        };
        let require_equip_body = matches!(binding.host_kind, HeadingHostKind::Equip { .. });
        if !printed_heading_line_matches(face_text, binding.line, binding.label, require_equip_body)
        {
            continue;
        }
        let mut matched_src = program.abilities.iter().filter(|cand| {
            !cand.key.is_empty()
                && cand.key == binding.host_key
                && resolved_heading_face_id(record, program, cand) == Some(binding.face)
                && cand.source_line() == Some(binding.line)
        });
        let Some(src) = matched_src.next() else {
            continue;
        };
        if matched_src.next().is_some() {
            continue;
        }
        let face_abilities = if binding.face == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let host_ok = match binding.host_kind {
            HeadingHostKind::Equip { catalog_key } => {
                if !actual_keywords.contains("equip")
                    || src.template_id() != Some("printed-keyword-list-v1")
                {
                    false
                } else {
                    let mut matched_catalog = program.abilities.iter().filter(|cand| {
                        !cand.key.is_empty()
                            && cand.key == catalog_key
                            && resolved_heading_face_id(record, program, cand)
                                == Some(binding.face)
                    });
                    let catalog_src_ok =
                        matched_catalog.next().is_some() && matched_catalog.next().is_none();
                    let catalog_lowered_ok = face_abilities.iter().any(|ab| {
                        ab.id.as_str() == catalog_key
                            && matches!(ab.kind, AbilityKind::Activated { .. })
                            && ab
                                .instructions
                                .iter()
                                .any(|op| matches!(op, Operation::AttachSource { .. }))
                    });
                    catalog_src_ok && catalog_lowered_ok
                }
            }
            HeadingHostKind::QualifiedContinuousWithActivatedCompanion { companion_key } => {
                let outer_ok = face_abilities.iter().any(|ab| {
                    ab.id.as_str() == binding.host_key
                        && matches!(ab.kind, AbilityKind::QualifiedContinuous { .. })
                });
                let mut matched_companion = program.abilities.iter().filter(|cand| {
                    !cand.key.is_empty()
                        && cand.key == companion_key
                        && resolved_heading_face_id(record, program, cand) == Some(binding.face)
                        && cand.source_line() == Some(binding.line)
                });
                let companion_src_ok =
                    matched_companion.next().is_some() && matched_companion.next().is_none();
                let companion_lowered_ok = face_abilities.iter().any(|ab| {
                    ab.id.as_str() == companion_key
                        && matches!(ab.kind, AbilityKind::Activated { .. })
                });
                outer_ok && companion_src_ok && companion_lowered_ok
            }
            HeadingHostKind::StatDefinition => face_abilities.iter().any(|ab| {
                matches!(ab.kind, AbilityKind::StatDefinition { .. })
                    && (ab.id.as_str() == binding.host_key
                        || ab.id == format!("{}:power", binding.host_key)
                        || ab.id == format!("{}:toughness", binding.host_key))
            }),
            other => face_abilities.iter().any(|ab| {
                ab.id.as_str() == binding.host_key && ability_kind_matches_heading(&ab.kind, other)
            }),
        };
        if host_ok {
            actual_keywords.insert(binding.label.to_string());
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum ModalHostKind {
    Spell,
    Triggered,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct ModalBulletBinding {
    pub(super) ordinal: u16,
    pub(super) line: u32,
    pub(super) label: &'static str,
    /// `true` when the bullet heading is an expected keyword tag to bind into
    /// `actual_keywords`; `false` for parity-only printed bullets (e.g. Secret
    /// Identity bullet 2 `"reveal"`).
    pub(super) bind_keyword: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct ModalHeadingBinding {
    pub(super) oracle_id: &'static str,
    pub(super) host_key: &'static str,
    pub(super) face: &'static str,
    pub(super) header_line: u32,
    pub(super) host_kind: ModalHostKind,
    pub(super) min_modes: u16,
    pub(super) max_modes: u16,
    pub(super) allow_repeat_modes: bool,
    pub(super) bullets: &'static [ModalBulletBinding],
}

/// Audited modal bullet-heading bindings for the 17 `mode-heading` cards in
/// `kw122_modal.md` (13 `Spell`, 4 `Triggered`, 38 printed bullet lines,
/// 37 bound keyword labels). *Secret Identity* verifies both printed bullets
/// and lowered modes while binding only bullet 1 (`"conceal"`).
/// *T'Pring, Never Parted* (`29775eb6-f658-4839-a434-2fa063069f1c`) remains
/// held out upstream; tiered, random-mode, and no-mode cards are excluded.
pub(super) const MODAL_HEADING_BINDINGS: &[ModalHeadingBinding] = &[
    ModalHeadingBinding {
        oracle_id: "101b2387-58a1-4ef9-8395-0024713e217b", // Test of Courage
        host_key: "101b2387-58a1-4ef9-8395-0024713e217b:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "alter the past",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "obliterate the transwarp network",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "1e2ee630-9d37-4396-ae18-697c1a3a4e62", // Pip-Boy 3000
        host_key: "1e2ee630-9d37-4396-ae18-697c1a3a4e62:trigger:front:n1",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Triggered,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "sort inventory",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "pick a perk",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 3,
                line: 4,
                label: "check map",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "4da9b548-898d-431b-8aa5-9cb7bf579219", // Set Phasers to . . .
        host_key: "4da9b548-898d-431b-8aa5-9cb7bf579219:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "stun",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "kill",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "78c423ad-1f8b-4262-b64f-a98899da9372", // Encounter the Unknown
        host_key: "78c423ad-1f8b-4262-b64f-a98899da9372:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "come in peace",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "shoot to kill",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "7d10ad59-e90d-4726-bd55-5680d7c21638", // You're Confronted by Robbers
        host_key: "7d10ad59-e90d-4726-bd55-5680d7c21638:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "stall for time",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "call for aid",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "8af57b80-bbc6-47ce-83f6-34ae8e2f5bd5", // Battle Menu
        host_key: "8af57b80-bbc6-47ce-83f6-34ae8e2f5bd5:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "attack",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "ability",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 3,
                line: 4,
                label: "magic",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 4,
                line: 5,
                label: "item",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "8cb700bb-daa5-4a26-bb84-e22bc11bdaff", // Test of Identity
        host_key: "8cb700bb-daa5-4a26-bb84-e22bc11bdaff:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "i am klingon",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "i am starfleet",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "9f1d416c-60de-4796-a513-097d1d9a2305", // Consider the Prime Directive
        host_key: "9f1d416c-60de-4796-a513-097d1d9a2305:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "interfere",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "observe",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "af2275ea-1085-4145-aa6b-36924d53d88a", // School Daze
        host_key: "af2275ea-1085-4145-aa6b-36924d53d88a:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "do homework",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "fight crime",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "beffaea5-beeb-4d4e-aca3-82c698caf6f8", // Test of Conviction
        host_key: "beffaea5-beeb-4d4e-aca3-82c698caf6f8:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "battle stations",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "begin negotiations",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "ccd248ec-1029-47cd-b6b4-876505efd9dd", // Ghastly Death Tyrant
        host_key: "ccd248ec-1029-47cd-b6b4-876505efd9dd:trigger:front:n1",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Triggered,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "disintegration ray",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "death ray",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "cd24de4f-ce88-4fbb-9e8d-93ea7c260b4c", // Test of Priorities
        host_key: "cd24de4f-ce88-4fbb-9e8d-93ea7c260b4c:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "power to engines",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "power to life support",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "d2664f28-49e1-46f8-a863-b217e961a57c", // Black Market Connections
        host_key: "d2664f28-49e1-46f8-a863-b217e961a57c:trigger:front:n1",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Triggered,
        min_modes: 1,
        max_modes: 3,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "sell contraband",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "buy information",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 3,
                line: 4,
                label: "hire a mercenary",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "e6637f9f-8293-43a5-a134-93799a016ecb", // Secret Identity
        host_key: "e6637f9f-8293-43a5-a134-93799a016ecb:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "conceal",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "reveal",
                bind_keyword: false,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "f1f77fb4-2c83-4cbf-894e-624abe6cd95f", // Perils of the Past
        host_key: "f1f77fb4-2c83-4cbf-894e-624abe6cd95f:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "use the relic",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "destroy the relic",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "f48f69c0-cca8-4f44-84cc-71e7cbbb9208", // Your Temple Is Under Attack
        host_key: "f48f69c0-cca8-4f44-84cc-71e7cbbb9208:spell:front",
        face: "front",
        header_line: 1,
        host_kind: ModalHostKind::Spell,
        min_modes: 1,
        max_modes: 1,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 2,
                label: "pray for protection",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 3,
                label: "strike a deal",
                bind_keyword: true,
            },
        ],
    },
    ModalHeadingBinding {
        oracle_id: "f536a518-160e-4267-89da-3d34accc6d2c", // Flash Thompson, Spider-Fan
        host_key: "f536a518-160e-4267-89da-3d34accc6d2c:trigger:front:n2",
        face: "front",
        header_line: 2,
        host_kind: ModalHostKind::Triggered,
        min_modes: 1,
        max_modes: 2,
        allow_repeat_modes: false,
        bullets: &[
            ModalBulletBinding {
                ordinal: 1,
                line: 3,
                label: "heckle",
                bind_keyword: true,
            },
            ModalBulletBinding {
                ordinal: 2,
                line: 4,
                label: "hero worship",
                bind_keyword: true,
            },
        ],
    },
];

/// Strict anchored modal bullet-heading matcher:
/// `^[ \t]*\u{2022}[ \t]+<label>[ \t]+\u{2014}[ \t]+\S`.
pub(super) fn modal_bullet_line_matches(face_text: &str, line_no: u32, label: &str) -> bool {
    let Some(idx) = line_no.checked_sub(1) else {
        return false;
    };
    let Some(line) = face_text.lines().nth(idx as usize) else {
        return false;
    };
    let Some(after_bullet) = line.trim_start().strip_prefix('\u{2022}') else {
        return false;
    };
    let trimmed = after_bullet.trim_start_matches(|c: char| c == ' ' || c == '\t');
    if trimmed.len() == after_bullet.len() {
        return false;
    }
    let Some(prefix) = trimmed.get(..label.len()) else {
        return false;
    };
    if !prefix.eq_ignore_ascii_case(label) {
        return false;
    }
    let Some(after_label) = trimmed.get(label.len()..) else {
        return false;
    };
    let after_ws = after_label.trim_start_matches(|c: char| c == ' ' || c == '\t');
    if after_ws.len() == after_label.len() {
        return false;
    }
    let Some(after_dash) = after_ws.strip_prefix('\u{2014}') else {
        return false;
    };
    let body = after_dash.trim_start_matches(|c: char| c == ' ' || c == '\t');
    body.len() != after_dash.len() && !body.trim().is_empty()
}

/// Strict evidence-gated modal bullet-heading binder for the 17 audited
/// `mode-heading` cards. All-or-nothing per modal host; inserts bound bullet
/// labels into `actual_keywords` only when:
/// 1. `record.oracle_id` matches an audited binding and every `bind_keyword`
///    bullet label is present in `expected_keywords`,
/// 2. the exact face's `header_line` ends with `\u{2014}`, every consecutive
///    bullet line matches `^• <label> — <body>` in exact printed ordinal order
///    (never sorted keyword order), and no extra bullet line follows,
/// 3. a unique source `AbilityIR` matches exact non-empty
///    `src.key == "{oracle_id}:{ability_id}" == binding.host_key`, face,
///    `source_line == binding.header_line`, and `target_schema` modal bounds
///    (`mode_count == 1`, `min_modes`, `max_modes`, `allow_repeat_modes`,
///    contiguous `mode_1..=mode_N` with non-empty `effects`), AND
/// 4. a unique lowered host `AbilityDefinition` on the same face matches
///    `binding.host_key`, `binding.host_kind`, exact lowered
///    `(mode_count, min_modes, max_modes, allow_repeat_modes)`, empty top-level
///    `targets`/`instructions`, `host.modes.len() == binding.bullets.len()`,
///    contiguous `ModeId(0..N)`, and non-empty `instructions` in every mode.
/// Caller MUST gate on `schema_version >= 6`.
pub(super) fn reconcile_modal_heading_keywords(
    record: &CardRecord,
    program: &CardProgram,
    primary_face_id: &str,
    expected_keywords: &BTreeSet<String>,
    primary_abilities: &[AbilityDefinition],
    secondary_abilities: &[AbilityDefinition],
    actual_keywords: &mut BTreeSet<String>,
) {
    for binding in MODAL_HEADING_BINDINGS {
        if binding.oracle_id != record.oracle_id {
            continue;
        }
        if !binding
            .bullets
            .iter()
            .filter(|b| b.bind_keyword)
            .all(|b| expected_keywords.contains(b.label))
        {
            continue;
        }
        let Some(face_text) = heading_face_oracle_text(record, binding.face, primary_face_id)
        else {
            continue;
        };
        let Some(header_idx) = binding.header_line.checked_sub(1) else {
            continue;
        };
        let Some(header_text) = face_text.lines().nth(header_idx as usize) else {
            continue;
        };
        if header_text.trim_start().starts_with('\u{2022}')
            || !header_text.trim_end().ends_with('\u{2014}')
        {
            continue;
        }
        let bullets_ok = binding.bullets.iter().enumerate().all(|(idx, bullet)| {
            let expected_ordinal = (idx as u16) + 1;
            let expected_line = binding.header_line.saturating_add((idx as u32) + 1);
            bullet.ordinal == expected_ordinal
                && bullet.line == expected_line
                && modal_bullet_line_matches(face_text, bullet.line, bullet.label)
        });
        if !bullets_ok {
            continue;
        }
        let after_last_idx = header_idx.saturating_add((binding.bullets.len() as u32) + 1);
        if face_text
            .lines()
            .nth(after_last_idx as usize)
            .is_some_and(|line| line.trim_start().starts_with('\u{2022}'))
        {
            continue;
        }

        let mut matched_src = program
            .abilities
            .iter()
            .filter(|cand| !cand.key.is_empty() && cand.key == binding.host_key);
        let Some(src) = matched_src.next() else {
            continue;
        };
        if matched_src.next().is_some()
            || src.ability_id.is_empty()
            || src.key != format!("{}:{}", record.oracle_id, src.ability_id)
            || resolved_heading_face_id(record, program, src) != Some(binding.face)
            || src.source_line() != Some(binding.header_line)
        {
            continue;
        }

        let Some(schema_map) = src.target_schema.as_ref().and_then(Value::as_object) else {
            continue;
        };
        let Some(src_mode_count) = schema_map
            .get("mode_count")
            .and_then(Value::as_u64)
            .and_then(|v| u16::try_from(v).ok())
        else {
            continue;
        };
        let src_min_modes = match schema_map.get("min_modes") {
            None => src_mode_count,
            Some(v) => match v.as_u64().and_then(|n| u16::try_from(n).ok()) {
                Some(n) => n,
                None => continue,
            },
        };
        let src_max_modes = match schema_map.get("max_modes") {
            None => src_mode_count,
            Some(v) => match v.as_u64().and_then(|n| u16::try_from(n).ok()) {
                Some(n) => n,
                None => continue,
            },
        };
        let src_allow_repeat = match schema_map.get("allow_repeat_modes") {
            None => false,
            Some(v) => match v.as_bool() {
                Some(b) => b,
                None => continue,
            },
        };
        let Some(src_modes) = schema_map.get("modes").and_then(Value::as_object) else {
            continue;
        };
        if src_mode_count != 1
            || src_min_modes != binding.min_modes
            || src_max_modes != binding.max_modes
            || src_allow_repeat != binding.allow_repeat_modes
            || src_modes.len() != binding.bullets.len()
        {
            continue;
        }
        let src_modes_ok = (1..=binding.bullets.len()).all(|ord| {
            src_modes
                .get(&format!("mode_{ord}"))
                .and_then(Value::as_object)
                .and_then(|m| m.get("effects"))
                .and_then(Value::as_array)
                .is_some_and(|fx| !fx.is_empty())
        });
        if !src_modes_ok {
            continue;
        }

        let face_abilities = if binding.face == primary_face_id {
            primary_abilities
        } else {
            secondary_abilities
        };
        let mut matched_host = face_abilities
            .iter()
            .filter(|ab| ab.id == binding.host_key);
        let Some(host) = matched_host.next() else {
            continue;
        };
        if matched_host.next().is_some() {
            continue;
        }
        let kind_ok = match binding.host_kind {
            ModalHostKind::Spell => matches!(host.kind, AbilityKind::Spell),
            ModalHostKind::Triggered => matches!(host.kind, AbilityKind::Triggered { .. }),
        };
        let (expected_mode_count, expected_min_modes, expected_max_modes) =
            if binding.min_modes == binding.max_modes {
                (
                    (binding.min_modes > 1).then_some(binding.min_modes),
                    None,
                    None,
                )
            } else {
                (None, Some(binding.min_modes), Some(binding.max_modes))
            };
        if !kind_ok
            || !host.targets.is_empty()
            || !host.instructions.is_empty()
            || host.mode_count != expected_mode_count
            || host.min_modes != expected_min_modes
            || host.max_modes != expected_max_modes
            || host.allow_repeat_modes != binding.allow_repeat_modes
            || host.modes.len() != binding.bullets.len()
        {
            continue;
        }
        let lowered_modes_ok = host.modes.iter().enumerate().all(|(idx, mode)| {
            mode.id == ModeId(idx as u16) && !mode.instructions.is_empty()
        });
        if !lowered_modes_ok {
            continue;
        }
        for bullet in binding.bullets {
            if bullet.bind_keyword {
                actual_keywords.insert(bullet.label.to_string());
            }
        }
    }
}

/// Strict composite-oracle face section extractor for MDFC/DFC records where
/// `record.faces` is empty and `record.oracle_text` encodes faces separated by
/// `\n//\n` with a leading `"{face_id}: "` prefix on the first line of each face.
pub(super) fn composite_face_oracle_text(record: &CardRecord, face_id: &str) -> Option<String> {
    if !record.faces.is_empty() || !record.oracle_text.contains("\n//\n") {
        return None;
    }
    let prefix = format!("{face_id}: ");
    let mut matches = record.oracle_text.split("\n//\n").filter_map(|section| {
        let rest = section.strip_prefix(&prefix)?;
        Some(rest.to_string())
    });
    let text = matches.next()?;
    matches.next().is_none().then_some(text)
}
