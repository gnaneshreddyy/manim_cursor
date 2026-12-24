from lessonkit import *


class WalkTheGrid(LessonScene):
    def construct(self):
        axes = self.place(graph([0, 6, 1], [0, 5, 1], equal=True), "main")
        a, b, c = axes.c2p(1, 1), axes.c2p(5, 4), axes.c2p(5, 1)

        with self.beat("question"):
            self.show("axes", axes, how="fade")
            dot_a, dot_b = Dot(a, color=YELLOW), Dot(b, color=YELLOW)
            name_a = formula("A (1, 1)", size=32, color=YELLOW).next_to(dot_a, DOWN, buff=0.12)
            name_b = formula("B (5, 4)", size=32, color=YELLOW).next_to(dot_b, UP, buff=0.12)
            self.show("point_a", VGroup(dot_a, name_a), how="fade", run_time=0.6)
            self.show("point_b", VGroup(dot_b, name_b), how="fade", run_time=0.6)
            direct = Line(a, b, color=INK, z_index=-1)
            self.show("direct", direct)

        with self.beat("two_steps"):
            run = Line(a, c, color=BLUE, stroke_width=6, z_index=-1)
            rise = Line(c, b, color=GREEN, stroke_width=6, z_index=-1)
            self.show("run", run)
            self.show("run_label", formula("4", color=BLUE).next_to(run, DOWN, buff=0.15), run_time=0.4)
            self.show("rise", rise)
            self.show("rise_label", formula("3", color=GREEN).next_to(rise, RIGHT, buff=0.18), run_time=0.4)
            self.measure_length("run_length", run, axes)
            self.measure_length("rise_length", rise, axes)

        with self.beat("pythagoras"):
            self.show("corner", RightAngle(run, rise, length=0.28, quadrant=(-1, 1), color=INK), run_time=0.6)
            self.measure_angle("corner_angle", run, rise)
            colors = {"run": BLUE, "rise": GREEN}
            self.show_side("sum", formula("d^2 = {{4^2 : run}} + {{3^2 : rise}}", colors=colors))
            self.show_side("total", formula("d^2 = 25"))

        with self.beat("answer"):
            result = self.show_side("result", formula("d = 5", color=YELLOW))
            label = formula("5", color=YELLOW).move_to(direct.get_center() + 0.32 * UP + 0.24 * LEFT)
            self.play(TransformFromCopy(result, label), direct.animate.set_color(YELLOW))
            self.name("distance_label", label)
            self.measure_length("distance", direct, axes)

        with self.beat("formula"):
            general = formula(
                "d = sqrt({{(x_2 - x_1)^2 : run}} + {{(y_2 - y_1)^2 : rise}})",
                colors={"run": BLUE, "rise": GREEN},
            )
            self.show("general", self.place(general, "footer"), run_time=2)
