from lessonkit import *


class AreaIsDistance(LessonScene):
    def construct(self):
        axes = graph([0, 5, 1], [0, 10, 2], 't "(s)"', 'v "(m/s)"', width=6.6, height=3.2)
        road = track(20, 5, width=6.6)
        self.place(VGroup(axes, road).arrange(DOWN, buff=0.75), "main")
        road.shift((axes.c2p(0, 0)[0] - road.n2p(0)[0]) * RIGHT)
        time = ValueTracker(0)

        def velocity(t):
            return 2 + 1.5 * t

        def position(t):
            return 2 * t + 0.75 * t**2

        def shaded():
            t = max(time.get_value(), 0.001)
            return region(axes, [(0, 0), (t, 0), (t, velocity(t)), (0, 2)], color=BLUE)

        body = car(RED)
        body.add_updater(lambda m: m.move_to(road.n2p(position(time.get_value()))).shift(0.28 * UP))

        with self.beat("setup"):
            self.show("axes", axes, how="fade")
            line = line_on(axes, 0, 2, 1.5, color=YELLOW)
            self.show("velocity_line", line)
            self.show("road", road, how="fade", run_time=0.6)
            self.show("car", body, how="fade", run_time=0.6)
            self.show_side("rule", formula("v = 2 + 1.5 t", color=YELLOW))
            self.measure_slope("acceleration", line, axes)

        with self.beat("drive"):
            area = always_redraw(shaded)
            self.show("area", area, how="fade", run_time=0.3)
            self.show_side("clock", readout("t =", lambda: time.get_value()), run_time=0.5)
            self.show_side(
                "distance", readout("x =", lambda: position(time.get_value()), color=RED), run_time=0.5
            )
            self.play(time.animate.set_value(4), run_time=5, rate_func=linear)
            self.measure_area("area_so_far", area, axes)
            self.measure_x("car_position", body, road)

        with self.beat("split"):
            rectangle = region(axes, [(0, 0), (4, 0), (4, 2), (0, 2)], color=GREEN)
            triangle = region(axes, [(0, 2), (4, 2), (4, 8)], color=PURPLE)
            self.name("rectangle", rectangle)
            self.name("triangle", triangle)
            self.play(FadeOut(area), FadeIn(rectangle, triangle))
            self.show("eight", formula("8", color=INK).move_to(axes.c2p(2, 1)), run_time=0.5)
            self.show("twelve", formula("12", color=INK).move_to(axes.c2p(3, 3.6)), run_time=0.5)
            self.measure_area("rectangle_area", rectangle, axes)
            self.measure_area("triangle_area", triangle, axes)

        with self.beat("symbols"):
            self.show_side(
                "formula",
                formula(
                    "x = {{v_0 t : r}} + {{frac(1, 2) a t^2 : t}}", colors={"r": GREEN, "t": PURPLE}
                ),
                run_time=2,
            )

        with self.beat("agree"):
            self.show_side("total", formula('8 + 12 = 20 "m"', color=RED))
            self.play(Indicate(body, color=RED))
