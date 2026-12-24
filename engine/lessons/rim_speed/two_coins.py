import numpy as np

from lessonkit import *


class TwoCoins(LessonScene):
    def construct(self):
        r = 1.1
        disc = Circle(radius=2 * r + 0.25, color=MUTED, fill_color=MUTED, fill_opacity=0.15)
        self.place(disc, "main")
        centre = disc.get_center()
        start = -20 * DEGREES
        turned = ValueTracker(0)

        def direction(offset=0.0):
            angle = start + turned.get_value() + offset
            return np.array([np.cos(angle), np.sin(angle), 0])

        def coin(distance, color):
            return always_redraw(
                lambda: Dot(centre + distance * direction(), radius=0.13, color=color, z_index=2)
            )

        def path(distance, color):
            return always_redraw(
                lambda: Arc(
                    radius=distance,
                    start_angle=start,
                    angle=max(turned.get_value(), 0.001),
                    arc_center=centre,
                    color=color,
                    stroke_width=6,
                )
            )

        def velocity(distance, color):
            def arrow():
                tail = centre + distance * direction()
                tip = tail + 0.8 * distance * direction(90 * DEGREES)
                return Arrow(tail, tip, buff=0, color=color, stroke_width=6, z_index=1)

            return always_redraw(arrow)

        spoke = always_redraw(lambda: Line(centre, centre + 2 * r * direction(), color=MUTED))

        with self.beat("setup"):
            self.show("disc", disc, how="fade")
            self.show("spoke", spoke, run_time=0.6)
            self.show("inner_coin", coin(r, BLUE), how="fade", run_time=0.5)
            self.show("outer_coin", coin(2 * r, YELLOW), how="fade", run_time=0.5)
            self.show_side("inner_radius", words("inner coin: radius $r$", color=BLUE))
            self.show_side("outer_radius", words("rim coin: radius $2 r$", color=YELLOW))

        with self.beat("same_angle"):
            inner_path, outer_path = path(r, BLUE), path(2 * r, YELLOW)
            self.name("inner_path", inner_path)
            self.name("outer_path", outer_path)
            self.add(inner_path, outer_path)
            first_spoke = DashedLine(centre, centre + 2 * r * direction(), color=MUTED)
            self.add(first_spoke)
            self.play(turned.animate.set_value(1), run_time=2.5)
            angle = Arc(radius=0.4, start_angle=start, angle=1, arc_center=centre, color=INK)
            mark = formula("theta", size=32).move_to(centre + 0.65 * direction(-0.5))
            self.show("angle", VGroup(angle, mark), run_time=0.6)

        with self.beat("longer_path"):
            self.show_side("arc_rule", formula("s = r theta"))
            self.play(Indicate(inner_path, color=BLUE), Indicate(outer_path, color=YELLOW))
            self.measure_ratio("path_ratio", outer_path, inner_path)

        with self.beat("speed"):
            inner_velocity, outer_velocity = velocity(r, BLUE), velocity(2 * r, YELLOW)
            self.show("inner_velocity", inner_velocity, how="fade", run_time=0.6)
            self.show("outer_velocity", outer_velocity, how="fade", run_time=0.6)
            self.show_side("speed_rule", formula("v = frac(s, t) = r frac(theta, t) = r omega"))
            self.measure_ratio("velocity_ratio", outer_velocity, inner_velocity)
            self.measure_angle("velocity_angle", outer_velocity, spoke)

        with self.beat("together"):
            self.hide("angle", first_spoke, "inner_path", "outer_path", run_time=0.4)
            self.play(turned.animate.set_value(1 + TAU), run_time=5, rate_func=linear)
