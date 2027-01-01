//! Asked before every thought of an agent on a voice call (agent/voice). Same money and same pause as `model.rs`, but
//! there is no run to look at: what is said on a call is saved when it has been heard. So this checks the agent itself.
//! It allows thinking only. For a tool, a run is still needed. Afterwards the call settles at `model.rs` like any other.

use serde::Deserialize;
use serde_json::Value;
use sqlx::PgPool;
use uuid::Uuid;

use crate::caller::Caller;
use crate::db::{self, Spend};
use crate::error::Error;
use crate::model::{Cost, most_usd};
use crate::routes::Call;
use crate::rules::{self, Agent};

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Talk {
    /// New for every try: each try is a new bill.
    pub call_id: Uuid,
    pub tenant_id: Uuid,
    pub agent_id: Uuid,
    pub model: String,
    pub most_in: u32,
    pub most_out: u32,
}

pub async fn reserve(pool: &PgPool, ask: &Talk) -> Result<Cost, Error> {
    let usd = most_usd(&ask.model, ask.most_in, ask.most_out)?;
    let mut tx = db::as_tenant(pool, ask.tenant_id).await?;
    db::one_at_a_time(&mut tx, ask.tenant_id).await?;
    let agent = sqlx::query!("SELECT role, version, revoked_at IS NOT NULL AS \"revoked!\" FROM agents WHERE id = $1", ask.agent_id)
        .fetch_optional(&mut *tx)
        .await?
        .ok_or_else(|| Error::Refused("this company has no such agent".into()))?;
    let settings = db::settings(&mut tx).await?;
    let caller = Caller::on_a_call(ask.agent_id, agent.version, Agent { working: true, revoked: agent.revoked, role: agent.role, tools: None });
    rules::may_work(&caller.agent, &settings).map_err(Error::Refused)?;
    let call = Call {
        call_id: ask.call_id,
        tenant_id: ask.tenant_id,
        run_id: Uuid::nil(),
        turn: 0,
        place: 0,
        tool: "model_call".into(),
        args: Value::Null,
    };
    db::check_budget(&mut tx, &call, &caller, &settings, Spend::Model(usd)).await?;
    sqlx::query!(
        "INSERT INTO usage (tenant_id, id, agent_id, agent_version, kind, name, usd) VALUES ($1, $2, $3, $4, 'model', $5, $6::float8::numeric)",
        ask.tenant_id,
        ask.call_id,
        ask.agent_id,
        agent.version,
        ask.model,
        usd
    )
    .execute(&mut *tx)
    .await?;
    tx.commit().await?;
    Ok(Cost { call_id: ask.call_id, usd })
}
