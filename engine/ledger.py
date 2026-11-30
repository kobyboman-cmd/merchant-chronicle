"""
Central Causal Provenance Graph (Directed Acyclic Graph) for tracking all non-routine
economic shifts, geopolitical shocks, and market anomalies.
"""

from __future__ import annotations
from typing import Dict, List, Optional, Any, Set
from .models import CausalEvent


class CausalLedger:
    """
    Maintains a Directed Acyclic Graph (DAG) of cause-and-effect events.
    Every major price swing, supply crunch, political decree, or caravan dump
    must be registered with an explicit upstream parent_event_id unless it is a root shock.
    """

    def __init__(self):
        self._events: Dict[str, CausalEvent] = {}
        self._children: Dict[str, List[str]] = {}  # parent_id -> list of child_ids
        self._next_auto_id: int = 1

    def generate_id(self, prefix: str = "evt") -> str:
        eid = f"{prefix}_{self._next_auto_id:04d}"
        self._next_auto_id += 1
        return eid

    def record_event(
        self,
        day: int,
        location_id: str,
        event_type: str,
        mechanical_delta: Dict[str, Any],
        truth_summary: str,
        parent_event_id: Optional[str] = None,
        event_id: Optional[str] = None,
        discovered_by_player: bool = False,
        actors_involved: Optional[List[str]] = None,
    ) -> CausalEvent:
        """
        Record a new causal event into the provenance graph.
        """
        if event_id is None:
            event_id = self.generate_id(prefix=event_type.lower())

        if event_id in self._events:
            raise ValueError(f"Event ID '{event_id}' already exists in CausalLedger.")

        if parent_event_id is not None and parent_event_id not in self._events:
            raise KeyError(
                f"Parent event '{parent_event_id}' does not exist in CausalLedger. "
                "Causal chains must be rooted in an existing event or set to None for root shocks."
            )

        event = CausalEvent(
            event_id=event_id,
            day=day,
            parent_event_id=parent_event_id,
            location_id=location_id,
            event_type=event_type,
            mechanical_delta=mechanical_delta,
            truth_summary=truth_summary,
            discovered_by_player=discovered_by_player,
            actors_involved=actors_involved or [],
        )

        self._events[event_id] = event
        self._children.setdefault(event_id, [])

        if parent_event_id is not None:
            self._children.setdefault(parent_event_id, []).append(event_id)

        return event

    def get_event(self, event_id: str) -> Optional[CausalEvent]:
        return self._events.get(event_id)

    def get_all_events(self) -> List[CausalEvent]:
        return list(self._events.values())

    @property
    def events(self) -> List[CausalEvent]:
        return list(self._events.values())

    def get_events_at(
        self, location_id: str, min_day: Optional[int] = None, max_day: Optional[int] = None
    ) -> List[CausalEvent]:
        results = [
            e for e in self._events.values()
            if e.location_id == location_id
            and (min_day is None or e.day >= min_day)
            and (max_day is None or e.day <= max_day)
        ]
        results.sort(key=lambda e: e.day)
        return results

    def trace_provenance(self, event_id: str) -> List[CausalEvent]:
        """
        Walk backward up the parent_event_id chain and return the complete
        causal sequence from root shock to this event (chronological order: root -> leaf).
        """
        if event_id not in self._events:
            raise KeyError(f"Event ID '{event_id}' not found in ledger.")

        chain: List[CausalEvent] = []
        curr_id: Optional[str] = event_id
        visited: Set[str] = set()

        while curr_id is not None:
            if curr_id in visited:
                raise RuntimeError(f"Causal cycle detected at event '{curr_id}'! Graph must be a DAG.")
            visited.add(curr_id)

            evt = self._events[curr_id]
            chain.append(evt)
            curr_id = evt.parent_event_id

        # Reverse so chain reads chronologically from Root Shock -> Local Symptom
        chain.reverse()
        return chain

    def investigate(
        self, location_id: str, depth: int = 1, current_day: Optional[int] = None
    ) -> List[CausalEvent]:
        """
        Simulates the player conducting forensic merchant investigations (e.g. taverns, guildhalls).
        Finds recent events at location_id and marks them as discovered_by_player = True.
        Then traverses backward up parent_event_id up to `depth` levels and marks them discovered too.
        Returns the list of newly discovered events.
        """
        local_events = self.get_events_at(location_id, max_day=current_day)
        newly_discovered: List[CausalEvent] = []

        for evt in local_events:
            curr: Optional[CausalEvent] = evt
            steps = 0
            while curr is not None and steps <= depth:
                if not curr.discovered_by_player:
                    curr.discovered_by_player = True
                    newly_discovered.append(curr)
                if curr.parent_event_id is None:
                    break
                curr = self._events.get(curr.parent_event_id)
                steps += 1

        return newly_discovered

    def get_verified_chains(self) -> List[List[CausalEvent]]:
        """
        Returns full causal chains where every node in the chain from root to symptom
        has been discovered by the player.
        """
        chains: List[List[CausalEvent]] = []
        # Find terminal leaves or market shifts that the player knows about
        for evt in self._events.values():
            if evt.discovered_by_player:
                full_chain = self.trace_provenance(evt.event_id)
                # Verify that all ancestors are also discovered
                if all(node.discovered_by_player for node in full_chain) and len(full_chain) > 1:
                    # Avoid duplicate subsets if a child is also verified
                    chains.append(full_chain)

        # Deduplicate chains that are strict prefixes of longer chains
        deduped: List[List[CausalEvent]] = []
        for c in chains:
            c_ids = [e.event_id for e in c]
            is_sub = False
            for other in chains:
                other_ids = [e.event_id for e in other]
                if len(other_ids) > len(c_ids) and other_ids[:len(c_ids)] == c_ids:
                    is_sub = True
                    break
            if not is_sub and c not in deduped:
                deduped.append(c)

        return deduped

    def get_unresolved_mysteries(self) -> List[Dict[str, Any]]:
        """
        Identifies market anomalies or shocks that the player directly observed or discovered,
        but whose upstream parents (root causes) remain undiscovered (discovered_by_player == False).
        These instruct the LLM chronicler to present open questions rather than hallucinating reasons.
        Only reports terminal discovered symptoms to avoid redundant intermediate mystery reports.
        """
        mysteries: List[Dict[str, Any]] = []

        for evt in self._events.values():
            # Player knows about this event (e.g. market crash, rival dump, local rumor)
            if evt.discovered_by_player:
                chain = self.trace_provenance(evt.event_id)
                undiscovered_ancestors = [node for node in chain if not node.discovered_by_player]

                if undiscovered_ancestors:
                    # Only report if no discovered child of this event also has undiscovered ancestors
                    children = self._children.get(evt.event_id, [])
                    discovered_children = [
                        self._events[cid] for cid in children
                        if cid in self._events and self._events[cid].discovered_by_player
                    ]
                    if not discovered_children:
                        # Partition chain into undiscovered vs discovered nodes
                        discovered_nodes = [node for node in chain if node.discovered_by_player]
                        highest_discovered = discovered_nodes[0] if discovered_nodes else None

                        discovered_steps = [
                            {
                                "step": idx,
                                "event_id": node.event_id,
                                "day": node.day,
                                "location_id": node.location_id,
                                "event_type": node.event_type,
                                "truth_summary": node.truth_summary,
                                "mechanical_delta": node.mechanical_delta,
                                "actors_involved": node.actors_involved,
                            }
                            for idx, node in enumerate(discovered_nodes, start=1)
                        ]

                        highest_desc = (
                            highest_discovered.truth_summary
                            if highest_discovered
                            else "No preceding cause uncovered"
                        )
                        highest_id = highest_discovered.event_id if highest_discovered else None

                        mysteries.append({
                            "observed_event_id": evt.event_id,
                            "day_observed": evt.day,
                            "location_id": evt.location_id,
                            "event_type": evt.event_type,
                            "observed_symptom": evt.truth_summary,
                            "mechanical_delta": evt.mechanical_delta,
                            "highest_discovered_event_id": highest_id,
                            "highest_discovered_cause": highest_desc,
                            "immediate_known_cause": highest_desc,
                            "discovered_chain_steps": discovered_steps,
                            "hidden_upstream_count": len(undiscovered_ancestors),
                            "deepest_unsolved_level": undiscovered_ancestors[-1].event_type,
                            "root_unsolved_level": undiscovered_ancestors[0].event_type,
                            "narrative_instruction_for_llm": (
                                f"The player forensically verified the causal sequence back to '{highest_desc}', "
                                f"leading to the observed symptom '{evt.truth_summary}', "
                                f"but {len(undiscovered_ancestors)} upstream root cause(s) remain hidden from their knowledge. "
                                f"You may narrate all {len(discovered_steps)} discovered chain steps with full authority, "
                                "but you are STRICTLY FORBIDDEN from revealing, guessing, or inventing the hidden upstream cause. "
                                f"Frame why '{highest_desc}' occurred as an active tavern mystery and unsolved merchant rumor."
                            ),
                        })

        return mysteries
