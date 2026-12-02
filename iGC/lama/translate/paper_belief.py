"""Preserve the paper initial formula in the bundled GC search formats."""

import os


def enabled():
    return os.environ.get("IGC_GC_PAPER_BELIEF") == "1"


class InitialFormula(object):
    def __init__(self, task, pddl):
        def literal(part):
            if isinstance(part, pddl.Atom):
                return part, True
            if isinstance(part, pddl.NegatedAtom):
                return part.negate(), False
            raise ValueError("Unsupported initial formula member: %s" % part)

        self.oneofs = [tuple(map(literal, form.parts)) for form in task.oneofs]
        self.clauses = [tuple(map(literal, form.parts)) for form in task.ors]
        self.atoms = set(atom for group in self.oneofs + self.clauses
                         for atom, _ in group)
        covered = set(atom for group in self.oneofs for atom, _ in group)
        if self.atoms != covered:
            raise ValueError("Initial clause atoms must have ONEOF choice coverage")

        for group in self.oneofs:
            atoms = [atom for atom, _ in group]
            if all(positive for _, positive in group) and len(atoms) == len(set(atoms)):
                continue
            if len(group) != 2 or group[0] != (group[1][0], not group[1][1]):
                raise ValueError("Unsupported paper ONEOF group: %s" % (group,))

    def worlds(self):
        """Enumerate conjunctions of ONEOF choices under the signed OR clauses."""
        stack = [(0, {})]
        while stack:
            index, values = stack.pop()
            if index == len(self.oneofs):
                yield values
                continue
            group = self.oneofs[index]
            if all(positive for _, positive in group):
                alternatives = (tuple((atom, atom == selected) for atom, _ in group)
                                for selected, _ in reversed(group))
            else:
                alternatives = ((term,) for term in reversed(group))
            for alternative in alternatives:
                if any(atom in values and values[atom] != positive
                       for atom, positive in alternative):
                    continue
                child = dict(values)
                child.update(alternative)
                if any(all(atom in child and child[atom] != positive
                           for atom, positive in clause)
                       for clause in self.clauses):
                    continue
                stack.append((index + 1, child))

    def explore(self, task, instantiate):
        fixed = task.init
        if self.atoms.intersection(fixed):
            raise ValueError("A fixed initial atom also occurs in a paper uncertainty group")
        # Reachability must include every possible positive fact. The SAS
        # initial assignment itself is taken from a single satisfying world.
        task.init = fixed + sorted(self.atoms, key=str)
        try:
            return instantiate.explore(task)
        finally:
            task.init = fixed

    def select_initial_state(self, task):
        first = next(self.worlds(), None)
        if first is None:
            raise ValueError("Paper initial formula has no satisfying world")
        task.init.extend(sorted((atom for atom, positive in first.items() if positive),
                                key=str))

    def _locations(self, strips_to_sas):
        result = {}
        for atom in self.atoms:
            locations = strips_to_sas.get(atom, ())
            if len(locations) != 1:
                raise ValueError("Initial atom has no unique native SAS value: %s" % atom)
            result[atom] = locations[0]
        return result

    def write_gc_belief(self, strips_to_sas, ranges):
        locations = self._locations(strips_to_sas)
        world_count = 0
        with open("belief", "w") as stream:
            for world in self.worlds():
                for atom in sorted(world, key=locations.__getitem__):
                    variable, value = locations[atom]
                    if not world[atom]:
                        value = ranges[variable] - 1
                    stream.write("var%d \n%d\n" % (variable, value))
                stream.write("END_BELIEF\n")
                world_count += 1
        print("Paper initial belief: %d native worlds" % world_count)

    def write_igc_belief(self, strips_to_sas):
        locations = self._locations(strips_to_sas)

        def write_groups(stream, groups, terminator):
            for group in groups:
                for atom, positive in group:
                    variable, value = locations[atom]
                    stream.write("var%d \n%d\n, \n" %
                                 (variable, value if positive else -value - 1))
                stream.write(terminator + "\n")

        for path in ("oneof", "oneof_initial"):
            with open(path, "w") as stream:
                if self.clauses:
                    stream.write("OR\n%d\n" % len(self.clauses))
                    write_groups(stream, self.clauses, "END_OR")
                stream.write("ONEOF\n%d\n" % len(self.oneofs))
                write_groups(stream, self.oneofs, "END_ONEOF")
        with open("oneofcombine", "w") as stream:
            stream.write("False\n")
        with open("belief", "w"):
            pass
        print("Paper initial belief: %d native ONEOF groups, %d OR clauses" %
              (len(self.oneofs), len(self.clauses)))
