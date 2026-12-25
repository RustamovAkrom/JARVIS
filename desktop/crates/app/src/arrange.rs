//! Where a window finds room among the others. Screen pixels.

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct Area {
    pub left: i32,
    pub top: i32,
    pub right: i32,
    pub bottom: i32,
}

impl Area {
    pub fn sized((left, top): (i32, i32), (width, height): (i32, i32)) -> Area {
        Area {
            left,
            top,
            right: left + width,
            bottom: top + height,
        }
    }

    /// Larger by this much on every side, or smaller.
    pub fn wider(self, by: i32) -> Area {
        Area {
            left: self.left - by,
            top: self.top - by,
            right: self.right + by,
            bottom: self.bottom + by,
        }
    }

    /// How much of the two lies on each other.
    pub fn shared(&self, other: &Area) -> i64 {
        let width = self.right.min(other.right) - self.left.max(other.left);
        let height = self.bottom.min(other.bottom) - self.top.max(other.top);
        i64::from(width.max(0)) * i64::from(height.max(0))
    }

    /// Moved in from an edge rather than leaving the screen.
    pub fn inside(self, screen: &Area) -> Area {
        let size = (self.right - self.left, self.bottom - self.top);
        let left = self.left.min(screen.right - size.0).max(screen.left);
        let top = self.top.min(screen.bottom - size.1).max(screen.top);
        Area::sized((left, top), size)
    }
}

pub fn is_free(area: &Area, others: &[Area]) -> bool {
    others.iter().all(|other| area.shared(other) == 0)
}

/// The upper left corner for a window of this size: columns from the right
/// edge, each filled from the top. When the screen is full it covers as little
/// as possible, and never exactly the same place as another one.
pub fn room(screen: &Area, size: (i32, i32), others: &[Area]) -> (i32, i32) {
    let mut across = vec![screen.right - size.0, screen.left];
    let mut down = vec![screen.top, screen.bottom - size.1];
    for other in others {
        across.extend([other.left - size.0, other.right, other.left - STEP]);
        down.extend([other.bottom, other.top - size.1, other.top + STEP]);
    }
    across.sort_unstable_by(|a, b| b.cmp(a));
    down.sort_unstable();
    let places = across
        .iter()
        .flat_map(|&left| down.iter().map(move |&top| (left, top)))
        .map(|spot| Area::sized(spot, size).inside(screen));
    places
        // The first of the best ones is taken.
        .min_by_key(|place| {
            let same = others
                .iter()
                .any(|other| (other.left, other.top) == (place.left, place.top));
            let covered = others.iter().map(|other| place.shared(other)).sum::<i64>();
            (covered > 0 && same, covered)
        })
        .map(|place| (place.left, place.top))
        .expect("there are always the corners")
}

/// Enough of a covered window stays in sight to take hold of it.
const STEP: i32 = 48;

#[cfg(test)]
mod tests {
    use super::*;

    const SCREEN: Area = Area {
        left: 0,
        top: 0,
        right: 1920,
        bottom: 1040,
    };

    fn fill(sizes: &[(i32, i32)], mut others: Vec<Area>) -> Vec<Area> {
        for &size in sizes {
            let place = Area::sized(room(&SCREEN, size, &others), size);
            assert_eq!(place, place.inside(&SCREEN), "on the screen");
            others.push(place);
        }
        others
    }

    #[test]
    fn windows_stand_side_by_side_without_covering() {
        let assistant = Area::sized((640, 800), (640, 240));
        let sizes = [(410, 300), (410, 500), (410, 700), (410, 350), (600, 400)];
        let all = fill(&sizes, vec![assistant]);
        for (i, one) in all.iter().enumerate() {
            assert!(is_free(one, &all[..i]), "{one:?} covers another");
        }
        assert_eq!((all[1].left, all[1].top), (1510, 0));
        assert_eq!((all[2].left, all[2].top), (1510, 300), "below it");
    }

    #[test]
    fn a_full_screen_still_shows_a_part_of_every_window() {
        let all = fill(&[(1000, 900); 6], vec![]);
        for (i, one) in all.iter().enumerate() {
            let same = |other: &Area| (other.left, other.top) == (one.left, one.top);
            assert!(!all[..i].iter().any(same), "{all:?}");
        }
    }

    #[test]
    fn a_window_stays_on_the_screen() {
        let second = Area::sized((-1000, 0), (1000, 800));
        let put = |spot| {
            let area = Area::sized(spot, (200, 100)).inside(&second);
            (area.left, area.top)
        };
        assert_eq!(put((-600, 700)), (-600, 700));
        // A screen that is gone, or an edge.
        assert_eq!(put((3000, -80)), (-200, 0));
        assert_eq!(put((-3000, 5000)), (-1000, 700));
    }

    #[test]
    fn a_window_larger_than_the_screen_starts_at_its_corner() {
        assert_eq!(room(&SCREEN, (3000, 2000), &[]), (0, 0));
    }
}
