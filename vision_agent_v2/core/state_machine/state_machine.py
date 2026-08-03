"""
Module 18: State Machine
IDLE -> PLAN -> EXECUTE -> WAIT -> VERIFY -> UPDATE_STATE -> NEXT_STEP -> FINISHED
Now supports ExecutionResult consumption and 3-strike replanning logic.
"""
from enum import Enum
import time

from ..logger import agent_logger
from ..world_state.world_state_manager import world_state

class AgentState(Enum):
    IDLE = "IDLE"
    PLAN = "PLAN"
    EXECUTE = "EXECUTE"
    WAIT = "WAIT"
    VERIFY = "VERIFY"
    UPDATE_STATE = "UPDATE_STATE"
    NEXT_STEP = "NEXT_STEP"
    RECOVER = "RECOVER"
    REPLAN = "REPLAN"
    FINISHED = "FINISHED"

class StateMachine:
    def __init__(self, planner_engine, execution_scheduler, perception_engine, recovery_engine):
        self.current_state = AgentState.IDLE
        self.planner = planner_engine
        self.scheduler = execution_scheduler
        self.perception = perception_engine
        self.recovery = recovery_engine
        
    def transition_to(self, new_state: AgentState):
        agent_logger.log_event("StateMachine", "Transition", {"from": self.current_state.value, "to": new_state.value})
        self.current_state = new_state
        world_state.update_planner_state(self.current_state.value)
        
    def run(self, user_request: str):
        self.transition_to(AgentState.PLAN)
        
        while self.current_state != AgentState.FINISHED:
            try:
                if self.current_state == AgentState.PLAN:
                    self._do_plan(user_request)
                elif self.current_state == AgentState.EXECUTE:
                    self._do_execute()
                elif self.current_state == AgentState.WAIT:
                    self._do_wait()
                elif self.current_state == AgentState.VERIFY:
                    self._do_verify()
                elif self.current_state == AgentState.UPDATE_STATE:
                    self._do_update_state()
                elif self.current_state == AgentState.NEXT_STEP:
                    self._do_next_step()
                elif self.current_state == AgentState.RECOVER:
                    self._do_recover()
                elif self.current_state == AgentState.REPLAN:
                    self._do_replan(user_request)
            except Exception as e:
                agent_logger.error(f"State machine crashed in {self.current_state}: {e}")
                self.transition_to(AgentState.RECOVER)

    def _do_plan(self, user_request: str):
        self.planner.generate_plan(user_request)
        if self.planner.has_tasks():
            self.transition_to(AgentState.EXECUTE)
        else:
            self.transition_to(AgentState.FINISHED)

    def _do_replan(self, user_request: str):
        agent_logger.warning("3-strike limit exceeded or severe failure. Forcing Re-Plan.")
        self.perception.update_world_state()
        self.transition_to(AgentState.PLAN)

    def _do_execute(self):
        # execute_next_node now returns an ExecutionResult (stale check, NoOp check, etc.)
        exec_result = self.scheduler.execute_next_node()
        
        if not exec_result.issued:
            # Action was rejected (e.g. stale target)
            self.transition_to(AgentState.RECOVER)
        elif not exec_result.verification_passed:
            # Action was issued but Level 1 or Level 2 Verification failed
            self.transition_to(AgentState.RECOVER)
        else:
            # Execution and inline verification passed
            self.transition_to(AgentState.WAIT)

    def _do_wait(self):
        time.sleep(2)
        self.transition_to(AgentState.VERIFY)

    def _do_verify(self):
        # Verification for non-mouse actions (OS Open, etc.)
        # Mouse actions are now verified inline inside execute_next_node
        verified = self.perception.verify_last_action()
        if verified:
            self.transition_to(AgentState.UPDATE_STATE)
        else:
            self.transition_to(AgentState.RECOVER)

    def _do_update_state(self):
        self.perception.update_world_state()
        self.transition_to(AgentState.NEXT_STEP)

    def _do_next_step(self):
        if self.scheduler.has_more_nodes():
            self.transition_to(AgentState.EXECUTE)
        else:
            self.transition_to(AgentState.FINISHED)

    def _do_recover(self):
        recovered = self.recovery.attempt_recovery()
        if recovered:
            self.transition_to(AgentState.EXECUTE)
        else:
            # Recovery engine returns False when retry count (3) is exceeded
            self.transition_to(AgentState.REPLAN)
