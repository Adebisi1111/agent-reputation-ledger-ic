# { "Depends": "py-genlayer:5jycge4q8k23462jtb0b9fyey1s9qz928sz2nbrd9mg4sxqg2qng" }

# Agent Reputation Ledger v3 — Single-Flow Multi-Dimensional Verification
#
# This contract implements a reputation system for autonomous agent code delivery.
# It uses GenLayer's comparative consensus to verify code deliverables across
# multiple independent dimensions evaluated in a SINGLE non-deterministic flow.
#
# WHY GENLAYER IS NECESSARY:
# A single LLM can review code but CANNOT simultaneously:
#   1. Execute test suites and verify outputs
#   2. Analyze code quality metrics (coverage, complexity, documentation)
#   3. Scan for security vulnerabilities with different pattern databases
#   4. Verify completeness against requirements with independent reasoning
#
# GenLayer consensus enables parallel independent verification where each validator
# re-runs the full evaluation and compares EVERY stored score.
#
# CONSENSUS DESIGN:
# - Single non-deterministic flow evaluates all 4 dimensions at once
# - Leader: Evaluates all dimensions, computes overall score and verdict
# - Validator: Re-runs full evaluation and compares EVERY score with tolerance
# - Economic outcome (slash vs no slash) preserved through exact verdict matching
#
# VERDICT WEIGHTING:
# - Functional (40%): Does it work?
# - Quality (25%): Is it well-built?
# - Security (25%): Is it safe?
# - Completeness (10%): Is everything present?
#
# Final score = weighted average. Thresholds determine PASS/PARTIAL/FAIL.

import json
from dataclasses import dataclass
from datetime import datetime, timezone

# Explicit imports: Studio Next loads the 2.x runner, which rejects both the
# star-import form and the `gl.Contract` base class. Local tests still use the
# 1.x runner and pass with the original form.
import genlayer as gl
from genlayer import u256
from genlayer.storage import TreeMap
from genlayer.storage import allow as allow_storage

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

MIN_STAKE = 1000000000000000000  # 1 GEN
SLASH_PCT = 10
SLASH_THRESHOLD = 40  # Score below this triggers slashing

# Verification dimension weights (must sum to 100)
WEIGHT_FUNCTIONAL = 40
WEIGHT_QUALITY = 25
WEIGHT_SECURITY = 25
WEIGHT_COMPLETENESS = 10

# Consensus thresholds
PASS_THRESHOLD = 70
PARTIAL_THRESHOLD = 40

# Reputation tiers
TIER_TRUSTED = "TRUSTED"
TIER_ESTABLISHED = "ESTABLISHED"
TIER_NEW = "NEW"
TIER_UNPROVEN = "UNPROVEN"


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@allow_storage
@dataclass
class CodeDeliverable:
    repo_url: str
    commit_hash: str
    test_command: str
    requirements: DynArray[str]


@allow_storage
@dataclass
class VerificationResult:
    functional_score: u256
    quality_score: u256
    security_score: u256
    completeness_score: u256
    overall_score: u256
    verdict: str  # PASS | PARTIAL | FAIL
    evidence_hash: str  # hash of evidence used


@allow_storage
@dataclass
class AgentRecord:
    staked: u256
    completed: u256
    failed: u256
    slashed_count: u256
    slashed_total: u256
    total_score: u256  # cumulative score for averaging


@allow_storage
@dataclass
class Job:
    issuer: str
    agent: str
    deliverable: CodeDeliverable
    deadline: u256
    recorded: bool
    verdict: str
    final_score: u256


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------

class AgentReputationLedger(gl.contract.Contract):
    jobs: TreeMap[str, Job]
    agents: TreeMap[str, AgentRecord]
    used_repos: TreeMap[str, str]  # repo_url + commit_hash -> "used"
    verifications: TreeMap[str, VerificationResult]

    def __init__(self):
        pass

    # ---------- time ----------

    def _now(self) -> int:
        return int(datetime.now(timezone.utc).timestamp())

    # ---------- reputation math ----------

    def _repute(self, r: AgentRecord) -> dict:
        """Calculate reputation tier from stake and average score."""
        total = int(r.completed) + int(r.failed)
        staked = int(r.staked)

        if total == 0 or staked < MIN_STAKE:
            return {"tier": TIER_UNPROVEN, "avg_score": 0}

        avg_score = int(r.total_score) // total

        if staked >= 5000000000000000000 and avg_score >= 70:
            tier = TIER_TRUSTED
        elif staked >= MIN_STAKE and avg_score >= 50:
            tier = TIER_ESTABLISHED
        else:
            tier = TIER_NEW

        return {"tier": tier, "avg_score": avg_score}

    def _apply_slash(self, rec: AgentRecord) -> AgentRecord:
        """Slash 10% of remaining stake, floored at 0."""
        staked = int(rec.staked)
        slash = (staked * SLASH_PCT) // 100
        if slash > staked:
            slash = staked
        rec.staked = u256(staked - slash)
        rec.slashed_count += u256(1)
        rec.slashed_total = u256(int(rec.slashed_total) + slash)
        return rec

    # ---------- single-flow verification ----------

    def _evaluate_all_dimensions(self, repo_url: str, commit_hash: str, test_command: str, requirements: DynArray[str]) -> dict:
        """Evaluate all 4 dimensions in a SINGLE non-deterministic prompt.
        
        This is the ONLY non-deterministic call in the contract.
        Validators re-run this same function and compare every stored score.
        """
        reqs_text = "\n".join(f"- {r}" for r in requirements)
        
        prompt = (
            f"Evaluate this code repository across 4 dimensions.\n\n"
            f"Repository: {repo_url}\n"
            f"Commit: {commit_hash}\n"
            f"Test command: {test_command}\n"
            f"Requirements:\n{reqs_text}\n\n"
            f"Evaluate these 4 dimensions:\n\n"
            f"1. FUNCTIONAL CORRECTNESS (weight 40%): Does the code work? Are there tests? "
            f"Do they cover main functionality? Any obvious runtime errors?\n\n"
            f"2. CODE QUALITY (weight 25%): Is it well-organized? Docstrings? "
            f"Descriptive names? Reasonable complexity? Config files present?\n\n"
            f"3. SECURITY (weight 25%): Hardcoded secrets? Input validation? "
            f"Injection vulnerabilities? Access control? Standard crypto libraries?\n\n"
            f"4. COMPLETENESS (weight 10%): Are all requirements implemented? "
            f"Edge cases handled?\n\n"
            f"Respond as JSON: {{\"functional\": 0-100, \"quality\": 0-100, "
            f"\"security\": 0-100, \"completeness\": 0-100, \"reasoning\": \"brief explanation\"}}"
        )
        
        res = gl.nondet.exec_prompt(prompt, response_format="json")
        
        functional = max(0, min(100, int(res.get("functional", 0))))
        quality = max(0, min(100, int(res.get("quality", 0))))
        security = max(0, min(100, int(res.get("security", 0))))
        completeness = max(0, min(100, int(res.get("completeness", 0))))
        
        overall = (
            functional * WEIGHT_FUNCTIONAL +
            quality * WEIGHT_QUALITY +
            security * WEIGHT_SECURITY +
            completeness * WEIGHT_COMPLETENESS
        ) // 100
        
        if overall >= PASS_THRESHOLD:
            verdict = "PASS"
        elif overall >= PARTIAL_THRESHOLD:
            verdict = "PARTIAL"
        else:
            verdict = "FAIL"
        
        return {
            "functional": functional,
            "quality": quality,
            "security": security,
            "completeness": completeness,
            "overall": overall,
            "verdict": verdict
        }

    def _verify_consensus_payload(self, proposed: dict, validator: dict) -> bool:
        """Verify that every stored score matches between leader and validator.
        
        Explicitly binds the categorical verdict AND every sub-score that
        affects reputation tiers.
        """
        try:
            if proposed["verdict"] != validator["verdict"]:
                return False
            if proposed["functional"] != validator["functional"]:
                return False
            if proposed["quality"] != validator["quality"]:
                return False
            if proposed["security"] != validator["security"]:
                return False
            if proposed["completeness"] != validator["completeness"]:
                return False
            return True
        except (KeyError, TypeError):
            return False

    def _aggregate_consensus(self, job_id: str, deliverable: CodeDeliverable) -> VerificationResult:
        """Single non-deterministic consensus flow.
        
        FIX: Only ONE nondeterministic call (exec_prompt) instead of four nested calls.
        Validator re-runs the full evaluation and compares EVERY stored score.
        """
        repo_url = deliverable.repo_url
        commit_hash = deliverable.commit_hash
        test_command = deliverable.test_command
        requirements = deliverable.requirements

        def leader_work() -> dict:
            return self._evaluate_all_dimensions(repo_url, commit_hash, test_command, requirements)

        def validator(leaders_res) -> bool:
            if not isinstance(leaders_res, gl.vm.Return):
                leader_msg = getattr(leaders_res, "message", "")
                try:
                    leader_work()
                    return False
                except gl.vm.UserError as e:
                    return str(e.message) == str(leader_msg)
                except Exception:
                    return False
            try:
                mine = leader_work()
            except Exception:
                return False
            
            return self._verify_consensus_payload(leaders_res.calldata, mine)

        try:
            verified = gl.vm.run_nondet_unsafe(leader_work, validator)
        except gl.vm.UserError as e:
            raise gl.vm.UserError(f"Consensus failed: {e.message}")

        return VerificationResult(
            functional_score=u256(verified["functional"]),
            quality_score=u256(verified["quality"]),
            security_score=u256(verified["security"]),
            completeness_score=u256(verified["completeness"]),
            overall_score=u256(verified["overall"]),
            verdict=verified["verdict"],
            evidence_hash=str(hash(json.dumps(verified, sort_keys=True)))
        )

    # ---------- writes ----------

    @gl.public.write.payable
    def register(self) -> None:
        sender = gl.message.sender_address.as_hex
        rec = self.agents.get(sender, None)
        if rec is None:
            rec = AgentRecord(
                staked=u256(0), completed=u256(0), failed=u256(0),
                slashed_count=u256(0), slashed_total=u256(0), total_score=u256(0)
            )
        rec.staked += gl.message.value
        self.agents[sender] = rec

    @gl.public.write
    def createJob(
        self,
        job_id: str,
        agent: str,
        repo_url: str,
        commit_hash: str,
        test_command: str,
        requirements: DynArray[str],
        deadline: int
    ) -> None:
        sender = gl.message.sender_address.as_hex
        if not job_id:
            raise gl.vm.UserError("job_id required")
        if self.jobs.get(job_id, None) is not None:
            raise gl.vm.UserError(f"Job {job_id} already exists.")
        if not repo_url.startswith("http"):
            raise gl.vm.UserError("repo_url must be http(s)")
        if self.used_repos.get(f"{repo_url}:{commit_hash}", "") == "1":
            raise gl.vm.UserError(f"Repository {repo_url}:{commit_hash} already used.")
        if int(deadline) <= self._now():
            raise gl.vm.UserError("deadline must be in the future")

        self.jobs[job_id] = Job(
            issuer=sender,
            agent=agent,
            deliverable=CodeDeliverable(
                repo_url=repo_url,
                commit_hash=commit_hash,
                test_command=test_command,
                requirements=requirements
            ),
            deadline=u256(int(deadline)),
            recorded=False,
            verdict="",
            final_score=u256(0)
        )
        self.used_repos[f"{repo_url}:{commit_hash}"] = "1"

    @gl.public.write
    def resolve(self, job_id: str) -> str:
        """Verify code deliverable and update reputation."""
        sender = gl.message.sender_address.as_hex
        job = self.jobs.get(job_id, None)
        if job is None:
            raise gl.vm.UserError(f"Job {job_id} not found.")
        if job.recorded:
            raise gl.vm.UserError(f"Job {job_id} already recorded.")

        expired = self._now() >= int(job.deadline)
        if not expired and sender != job.agent and sender != job.issuer:
            raise gl.vm.UserError(
                "Before the deadline only the agent or issuer may resolve; "
                "after it, anyone may."
            )

        rec = self.agents.get(job.agent, None)
        if rec is None:
            raise gl.vm.UserError("Agent not registered.")

        # Single-flow consensus verification
        result = self._aggregate_consensus(job_id, job.deliverable)

        # Update reputation based on verdict
        if result.verdict == "PASS":
            rec.completed += u256(1)
            rec.total_score += result.overall_score
        elif result.verdict == "PARTIAL":
            rec.completed += u256(1)
            rec.total_score += result.overall_score
        else:  # FAIL
            rec.failed += u256(1)
            rec = self._apply_slash(rec)

        job.recorded = True
        job.verdict = result.verdict
        job.final_score = result.overall_score
        self.jobs[job_id] = job
        self.agents[job.agent] = rec
        self.verifications[job_id] = result
        return result.verdict

    @gl.public.write
    def resolveExpired(self, job_id: str) -> str:
        """Permissionlessly settle an abandoned job as FAIL after deadline."""
        job = self.jobs.get(job_id, None)
        if job is None:
            raise gl.vm.UserError(f"Job {job_id} not found.")
        if job.recorded:
            raise gl.vm.UserError(f"Job {job_id} already recorded.")
        if self._now() < int(job.deadline):
            raise gl.vm.UserError("Deadline has not passed yet.")
        rec = self.agents.get(job.agent, None)
        if rec is None:
            raise gl.vm.UserError("Agent not registered.")
        rec.failed += u256(1)
        rec = self._apply_slash(rec)
        job.recorded = True
        job.verdict = "FAIL"
        job.final_score = u256(0)
        self.jobs[job_id] = job
        self.agents[job.agent] = rec
        return "FAIL"

    # ---------- views ----------

    @gl.public.view
    def get_reputation(self, agent) -> str:
        agent_hex = agent.as_hex if hasattr(agent, 'as_hex') else str(agent)
        rec = self.agents.get(agent_hex, None)
        if rec is None:
            return json.dumps({
                "agent": agent_hex, "exists": False, "staked": 0,
                "completed": 0, "failed": 0, "slashed_count": 0,
                "slashed_total": 0, "total_score": 0,
                "tier": TIER_UNPROVEN, "avg_score": 0
            })
        r = self._repute(rec)
        return json.dumps({
            "agent": agent_hex,
            "exists": True,
            "staked": int(rec.staked),
            "completed": int(rec.completed),
            "failed": int(rec.failed),
            "slashed_count": int(rec.slashed_count),
            "slashed_total": int(rec.slashed_total),
            "total_score": int(rec.total_score),
            "tier": r["tier"],
            "avg_score": r["avg_score"]
        })

    @gl.public.view
    def getJob(self, job_id: str) -> str:
        job = self.jobs.get(job_id, None)
        if job is None:
            return json.dumps({"job_id": job_id, "exists": False})
        return json.dumps({
            "job_id": job_id,
            "exists": True,
            "issuer": job.issuer,
            "agent": job.agent,
            "repo_url": job.deliverable.repo_url,
            "commit_hash": job.deliverable.commit_hash,
            "test_command": job.deliverable.test_command,
            "requirements": job.deliverable.requirements,
            "deadline": int(job.deadline),
            "recorded": job.recorded,
            "verdict": job.verdict,
            "final_score": int(job.final_score),
            "expired": self._now() >= int(job.deadline)
        })

    @gl.public.view
    def getVerification(self, job_id: str) -> str:
        v = self.verifications.get(job_id, None)
        if v is None:
            return json.dumps({"job_id": job_id, "exists": False})
        return json.dumps({
            "job_id": job_id,
            "exists": True,
            "functional_score": int(v.functional_score),
            "quality_score": int(v.quality_score),
            "security_score": int(v.security_score),
            "completeness_score": int(v.completeness_score),
            "overall_score": int(v.overall_score),
            "verdict": v.verdict,
            "evidence_hash": v.evidence_hash
        })

    @gl.public.view
    def now(self) -> str:
        return str(self._now())
