# Metrics reference

Generated from the exporter's metric catalogue (`scripts/gen_metrics_doc.py`). All metrics are gauges unless marked counter. Per-UID labels: `netuid`, `uid`, `hotkey`, `role` (`validator` if the UID holds a validator permit, else `miner`) and `alias` (set for hotkeys you `--watch`, empty otherwise).

Units: `_tao` and `_alpha` are whole tokens (not rao). `_blocks` are 12-second blocks. Scores (`incentive`, `consensus`, `dividends`) are shares from 0 to 1.

## Exporter

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `bittensor_exporter_build_info` | gauge | version, network | Exporter version and target network. |
| `bittensor_exporter_up` | gauge | - | 1 if the last poll of the chain succeeded. |
| `bittensor_exporter_polls_total` | counter | - | Chain polls attempted. |
| `bittensor_exporter_poll_errors_total` | counter | stage | Poll failures by stage (chain, metagraph:<netuid>, overview). |
| `bittensor_exporter_poll_duration_seconds` | gauge | - | Wall time of the last poll. |
| `bittensor_exporter_last_success_timestamp_seconds` | gauge | - | Unix time of the last successful poll. |
| `bittensor_exporter_snapshot_age_seconds` | gauge | - | Age of the snapshot being served. Grows while the chain is unreachable. |

## Chain

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `bittensor_chain_head_block` | gauge | - | Best block number seen by the endpoint. |
| `bittensor_chain_finalized_block` | gauge | - | Latest finalized block number. |
| `bittensor_chain_finality_lag_blocks` | gauge | - | Head minus finalized block. |
| `bittensor_chain_head_timestamp_seconds` | gauge | - | Unix time stamped in the head block. |
| `bittensor_chain_rpc_latency_seconds` | gauge | - | Round trip of a head-block read. |

## Network overview (every subnet)

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `bittensor_network_subnets` | gauge | - | Number of subnets on the network. |
| `bittensor_network_subnet_neurons` | gauge | netuid, state | Registered UIDs per subnet. |
| `bittensor_network_subnet_registration_burn_tao` | gauge | netuid | TAO burned to register a UID, per subnet. |
| `bittensor_network_subnet_tempo_blocks` | gauge | netuid | Blocks per epoch, per subnet. |

## Monitored subnets

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `bittensor_subnet_info` | gauge | netuid, name, symbol | Monitored subnet name and token symbol. |
| `bittensor_subnet_block` | gauge | netuid | Block the metagraph was read at. |
| `bittensor_subnet_snapshot_age_seconds` | gauge | netuid | Seconds since this subnet's metagraph was last read successfully. Grows while its reads fail. |
| `bittensor_subnet_neurons` | gauge | netuid | Registered UIDs. |
| `bittensor_subnet_max_neurons` | gauge | netuid | UID capacity. |
| `bittensor_subnet_validators` | gauge | netuid | UIDs holding a validator permit. |
| `bittensor_subnet_max_validators` | gauge | netuid | Validator permit capacity. |
| `bittensor_subnet_active_neurons` | gauge | netuid | UIDs the chain marks active. |
| `bittensor_subnet_tempo_blocks` | gauge | netuid | Blocks per epoch. |
| `bittensor_subnet_blocks_since_epoch` | gauge | netuid | Blocks since the last epoch ran. |
| `bittensor_subnet_blocks_until_epoch` | gauge | netuid | Blocks until the next epoch. |
| `bittensor_subnet_activity_cutoff_blocks` | gauge | netuid | Blocks without an update before a UID is marked inactive. |
| `bittensor_subnet_immunity_period_blocks` | gauge | netuid | Blocks a new UID is protected from pruning. |
| `bittensor_subnet_weights_rate_limit_blocks` | gauge | netuid | Minimum blocks between weight updates. |
| `bittensor_subnet_commit_reveal_enabled` | gauge | netuid | 1 if commit-reveal weights are on. |
| `bittensor_subnet_registration_allowed` | gauge | netuid | 1 if registration is open. |
| `bittensor_subnet_registration_burn_tao` | gauge | netuid | TAO burned to register a UID. |
| `bittensor_subnet_alpha_price_tao` | gauge | netuid | Spot price of the subnet token in TAO. |
| `bittensor_subnet_alpha_moving_price_tao` | gauge | netuid | Moving average price in TAO. |
| `bittensor_subnet_pool_tao` | gauge | netuid | TAO reserve in the subnet pool. |
| `bittensor_subnet_pool_alpha` | gauge | netuid | Alpha reserve in the subnet pool. |
| `bittensor_subnet_unhealthy_neurons` | gauge | netuid, role, severity | UIDs with at least one issue, by worst severity and role. |
| `bittensor_subnet_stale_validators` | gauge | netuid | Permit holders past the stale-weights warning threshold. |

## Neurons (per UID)

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `bittensor_neuron_info` | gauge | netuid, uid, hotkey, coldkey, role, alias, axon, identity | Static facts about a UID. |
| `bittensor_neuron_incentive` | gauge | netuid, uid, hotkey, role, alias | Incentive share, 0..1. |
| `bittensor_neuron_consensus` | gauge | netuid, uid, hotkey, role, alias | Consensus score, 0..1. |
| `bittensor_neuron_dividends` | gauge | netuid, uid, hotkey, role, alias | Dividend share, 0..1. |
| `bittensor_neuron_emission_alpha` | gauge | netuid, uid, hotkey, role, alias | Alpha emitted to the UID in the last epoch. |
| `bittensor_neuron_stake_alpha` | gauge | netuid, uid, hotkey, role, alias | Alpha staked on the hotkey. |
| `bittensor_neuron_stake_tao` | gauge | netuid, uid, hotkey, role, alias | TAO (root) stake on the hotkey. |
| `bittensor_neuron_stake_weight_alpha` | gauge | netuid, uid, hotkey, role, alias | Total stake weight in alpha. |
| `bittensor_neuron_active` | gauge | netuid, uid, hotkey, role, alias | 1 if the chain marks the UID active. |
| `bittensor_neuron_validator_permit` | gauge | netuid, uid, hotkey, role, alias | 1 if the UID holds a validator permit. |
| `bittensor_neuron_last_update_block` | gauge | netuid, uid, hotkey, role, alias | Block of the UID's last update. |
| `bittensor_neuron_blocks_since_update` | gauge | netuid, uid, hotkey, role, alias | Blocks since the UID last updated (for validators: last set weights). |
| `bittensor_neuron_update_cutoff_ratio` | gauge | netuid, uid, hotkey, role, alias | blocks_since_update / activity_cutoff. At 1.0 the UID goes inactive. |
| `bittensor_neuron_registered_block` | gauge | netuid, uid, hotkey, role, alias | Block the UID was registered at. |
| `bittensor_neuron_immune` | gauge | netuid, uid, hotkey, role, alias | 1 while inside the immunity period. |
| `bittensor_neuron_immunity_remaining_blocks` | gauge | netuid, uid, hotkey, role, alias | Blocks of immunity left. |
| `bittensor_neuron_deregistration_rank` | gauge | netuid, uid, hotkey, role, alias | Position in the prune queue (1 = replaced first). Absent while immune. |
| `bittensor_neuron_axon_serving` | gauge | netuid, uid, hotkey, role, alias | 1 if an axon endpoint is published. |
| `bittensor_neuron_health_status` | gauge | netuid, uid, hotkey, role, alias | Worst issue severity: 0 ok, 1 warning, 2 critical. |
| `bittensor_neuron_issue` | gauge | netuid, uid, hotkey, role, alias, code, severity | One series per open health issue. |

## Watched hotkeys

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `bittensor_watched_hotkey_registered` | gauge | netuid, hotkey, alias | 1 if a watched hotkey holds a UID on the subnet, 0 if it was deregistered. |
| `bittensor_watched_hotkey_uid` | gauge | netuid, hotkey, alias | Current UID of a watched hotkey. |
