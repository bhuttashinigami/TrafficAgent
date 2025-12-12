import streamlit as st
import streamlit.components.v1 as components
import time
import random
import sqlite3
from datetime import datetime
from pydantic import BaseModel, Field, field_validator
from typing import Dict, List, Optional
from enum import Enum

from enum import Enum

# Pydantic Models for Validation
class SignalDirection(str, Enum):
    NORTH = "north"
    SOUTH = "south"
    EAST = "east"
    WEST = "west"

class TrafficSignalTiming(BaseModel):
    """Pydantic model to validate individual signal timing data"""
    direction: SignalDirection
    current_time: int = Field(ge=0, le=60, description="Current green time in seconds")
    last_time: int = Field(ge=0, le=60, description="Previous green time in seconds")
    car_count: int = Field(ge=0, le=100, description="Number of cars waiting")
    
    @field_validator('current_time', 'last_time')
    @classmethod
    def validate_timing(cls, v):
        if v < 0:
            raise ValueError("Timing cannot be negative")
        if v > 60:
            raise ValueError("Timing exceeds maximum allowed (60 seconds)")
        return v
    
    class Config:
        use_enum_values = True

class TrafficCycleData(BaseModel):
    """Pydantic model to validate complete cycle data before database insertion"""
    cycle_number: int = Field(gt=0, description="Cycle sequence number")
    timestamp: datetime = Field(default_factory=datetime.now)
    current_green_signal: SignalDirection
    high_traffic_road: SignalDirection
    north_signal: TrafficSignalTiming
    south_signal: TrafficSignalTiming
    east_signal: TrafficSignalTiming
    west_signal: TrafficSignalTiming
    total_cars: int = Field(ge=0, description="Total cars in all directions")
    average_wait_time: float = Field(ge=0.0, description="Average wait time across signals")
    efficiency_score: float = Field(ge=0.0, le=100.0, description="Traffic management efficiency score")
    
    @field_validator('efficiency_score')
    @classmethod
    def validate_efficiency(cls, v):
        if not 0 <= v <= 100:
            raise ValueError("Efficiency score must be between 0 and 100")
        return v
    
    def calculate_efficiency(self) -> float:
        """Calculate efficiency based on traffic distribution and wait times"""
        # Lower total cars and balanced distribution = higher efficiency
        total = self.total_cars
        max_possible = 400  # 4 directions * 100 max cars
        
        # Penalize if total cars is high
        traffic_penalty = (total / max_possible) * 50
        
        # Reward balanced wait times (lower variance = better)
        wait_times = [
            self.north_signal.last_time,
            self.south_signal.last_time,
            self.east_signal.last_time,
            self.west_signal.last_time
        ]
        avg_wait = sum(wait_times) / 4
        variance = sum((wt - avg_wait) ** 2 for wt in wait_times) / 4
        balance_score = max(0, 50 - variance)
        
        efficiency = max(0, min(100, balance_score - traffic_penalty))
        return round(efficiency, 2)
    
    class Config:
        use_enum_values = True

class TrafficIntersectionAgent:
    def __init__(self, high_traffic_road='north'):
        """
        Initialize traffic intersection agent
        high_traffic_road: 'north', 'south', 'east', or 'west'
        """
        self.high_traffic_road = high_traffic_road
        # Start with heavier load on the chosen high-traffic road
        self.traffic_counts = {
            'north': random.randint(6, 10),
            'south': random.randint(6, 10),
            'east': random.randint(6, 10),
            'west': random.randint(6, 10),
        }
        self.traffic_counts[self.high_traffic_road] = random.randint(18, 26)
        self.current_green = 'north'
        self.green_time_elapsed = 0
        self.green_timings = {
            'north': {'current': 0, 'last': 0},
            'south': {'current': 0, 'last': 0},
            'east': {'current': 0, 'last': 0},
            'west': {'current': 0, 'last': 0}
        }
        self.min_green_time = 5  # Minimum green time in seconds
        self.base_green_time = 10  # Base green time
        self.max_queue = 100  # cap for visualization scaling
        self.running = True
        self.cycle_number = 0
        
    def calculate_green_time(self, road):
        """Calculate green time based on traffic density"""
        traffic = self.traffic_counts[road]
        # More cars = more green time (adaptive algorithm)
        extra_time = min(traffic // 2, 20)  # Max 20 extra seconds
        return self.base_green_time + extra_time
    
    def add_traffic(self):
        """Simulate traffic arriving at intersection"""
        for road in self.traffic_counts.keys():
            if road != self.current_green:
                # High-traffic road gets a larger inflow when not green
                if road == self.high_traffic_road:
                    increment = random.randint(4, 8)
                else:
                    increment = random.randint(1, 3)
                self.traffic_counts[road] = min(self.traffic_counts[road] + increment, self.max_queue)
            else:
                # Cars pass through on green light; drain but keep some backlog 
                drain = random.randint(3, 6) if road == self.high_traffic_road else random.randint(4, 8)
                self.traffic_counts[road] = max(self.traffic_counts[road] - drain, 0)
    
    def switch_light(self):
        """Switch to next traffic light in cyclic order"""
        # Record last green time
        self.green_timings[self.current_green]['last'] = self.green_time_elapsed
        
        # Cyclic order: north -> east -> south -> west -> north...
        roads = ['north', 'east', 'south', 'west']
        current_idx = roads.index(self.current_green)
        next_road = roads[(current_idx + 1) % 4]
        
        # Check if we completed a full cycle (going back to north)
        cycle_complete = (self.current_green == 'west' and next_road == 'north')
        
        self.current_green = next_road
        self.green_time_elapsed = 0
        
        return cycle_complete
    
    def run_cycle(self):
        """Run one cycle of the traffic system"""
        self.add_traffic()
        self.green_time_elapsed += 1
        self.green_timings[self.current_green]['current'] = self.green_time_elapsed
        
        # Calculate required green time for current road
        required_time = self.calculate_green_time(self.current_green)
        
        # Switch if minimum time passed and required time reached
        cycle_complete = False
        if self.green_time_elapsed >= max(self.min_green_time, required_time):
            cycle_complete = self.switch_light()
            if cycle_complete:
                self.cycle_number += 1
        
        return cycle_complete

def save_to_database(agent):
    """Save current cycle data to SQLite database with Pydantic validation"""
    try:
        # Create individual signal timing objects with validation
        north_signal = TrafficSignalTiming(
            direction=SignalDirection.NORTH,
            current_time=agent.green_timings['north']['current'],
            last_time=agent.green_timings['north']['last'],
            car_count=agent.traffic_counts['north']
        )
        
        south_signal = TrafficSignalTiming(
            direction=SignalDirection.SOUTH,
            current_time=agent.green_timings['south']['current'],
            last_time=agent.green_timings['south']['last'],
            car_count=agent.traffic_counts['south']
        )
        
        east_signal = TrafficSignalTiming(
            direction=SignalDirection.EAST,
            current_time=agent.green_timings['east']['current'],
            last_time=agent.green_timings['east']['last'],
            car_count=agent.traffic_counts['east']
        )
        
        west_signal = TrafficSignalTiming(
            direction=SignalDirection.WEST,
            current_time=agent.green_timings['west']['current'],
            last_time=agent.green_timings['west']['last'],
            car_count=agent.traffic_counts['west']
        )
        
        # Calculate total cars and average wait time
        total_cars = sum(agent.traffic_counts.values())
        avg_wait = sum(agent.green_timings[d]['last'] for d in ['north', 'south', 'east', 'west']) / 4
        
        # Create complete cycle data object with validation
        cycle_data = TrafficCycleData(
            cycle_number=agent.cycle_number,
            current_green_signal=agent.current_green,  # Already a string
            high_traffic_road=agent.high_traffic_road,  # Already a string
            north_signal=north_signal,
            south_signal=south_signal,
            east_signal=east_signal,
            west_signal=west_signal,
            total_cars=total_cars,
            average_wait_time=round(avg_wait, 2),
            efficiency_score=0  # Will be calculated
        )
        
        # Calculate efficiency score
        cycle_data.efficiency_score = cycle_data.calculate_efficiency()
        
        # Insert into database
        conn = sqlite3.connect('signalData.db')
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO signal_cycles (
                cycle_number,
                north_current_time,
                north_last_time,
                south_current_time,
                south_last_time,
                east_current_time,
                east_last_time,
                west_current_time,
                west_last_time,
                current_green_signal,
                high_traffic_road,
                north_cars,
                south_cars,
                east_cars,
                west_cars
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            cycle_data.cycle_number,
            cycle_data.north_signal.current_time,
            cycle_data.north_signal.last_time,
            cycle_data.south_signal.current_time,
            cycle_data.south_signal.last_time,
            cycle_data.east_signal.current_time,
            cycle_data.east_signal.last_time,
            cycle_data.west_signal.current_time,
            cycle_data.west_signal.last_time,
            cycle_data.current_green_signal,  # Already a string from Pydantic
            cycle_data.high_traffic_road,  # Already a string from Pydantic
            cycle_data.north_signal.car_count,
            cycle_data.south_signal.car_count,
            cycle_data.east_signal.car_count,
            cycle_data.west_signal.car_count
        ))
        
        conn.commit()
        conn.close()
        
        return cycle_data  # Return validated data
        
    except ValueError as ve:
        st.error(f"Validation error: {ve}")
        return None
    except sqlite3.Error as e:
        st.error(f"Database error: {e}")
        return None

def create_visualization_html(agent):
    """Generate HTML visualization matching the original design"""
    state = {
        'traffic_counts': agent.traffic_counts,
        'current_green': agent.current_green,
        'green_timings': agent.green_timings,
        'high_traffic_road': agent.high_traffic_road
    }
    
    html = f"""
<!DOCTYPE html>
<html>
<head>
    <style>
        body {{
            font-family: Arial, sans-serif;
            display: flex;
            flex-direction: column;
            align-items: center;
            background: #1a1a2e;
            color: white;
            padding: 20px;
            margin: 0;
        }}
        #intersection {{
            position: relative;
            width: 500px;
            height: 500px;
            margin: 30px auto;
        }}
        .road {{
            position: absolute;
            background: #555;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 24px;
            font-weight: bold;
        }}
        .vertical {{ width: 120px; height: 500px; left: 190px; }}
        .horizontal {{ width: 500px; height: 120px; top: 190px; }}
        .center {{
            position: absolute;
            width: 120px;
            height: 120px;
            left: 190px;
            top: 190px;
            background: #333;
            border: 3px solid #666;
        }}
        .traffic-light {{
            position: absolute;
            width: 30px;
            height: 30px;
            border-radius: 50%;
            border: 2px solid #333;
        }}
        .red {{ background: #ff4444; }}
        .green {{ background: #44ff44; box-shadow: 0 0 20px #44ff44; }}
        .label {{
            position: absolute;
            font-size: 18px;
            font-weight: bold;
            color: white;
        }}
        .traffic-info {{
            position: absolute;
            background: rgba(0,0,0,0.7);
            padding: 10px;
            border-radius: 5px;
            font-size: 14px;
        }}
        .bar {{
            width: 140px;
            height: 12px;
            background: #222;
            border: 1px solid #555;
            margin-top: 4px;
        }}
        .bar-fill {{
            height: 100%;
            background: linear-gradient(90deg, #4CAF50, #9cff57);
        }}
        .high-traffic {{
            color: #ff4444;
            font-weight: bold;
        }}
    </style>
</head>
<body>
    <div id="intersection">
        <!-- Vertical Road -->
        <div class="road vertical"></div>
        <!-- Horizontal Road -->
        <div class="road horizontal"></div>
        <!-- Center -->
        <div class="center"></div>
        
        <!-- Traffic Lights -->
        <div class="traffic-light {'green' if state['current_green'] == 'north' else 'red'}" style="left: 235px; top: 150px;"></div>
        <div class="traffic-light {'green' if state['current_green'] == 'south' else 'red'}" style="left: 235px; top: 320px;"></div>
        <div class="traffic-light {'green' if state['current_green'] == 'east' else 'red'}" style="left: 320px; top: 235px;"></div>
        <div class="traffic-light {'green' if state['current_green'] == 'west' else 'red'}" style="left: 150px; top: 235px;"></div>
        
        <!-- Labels -->
        <div class="label" style="left: 230px; top: 20px;">NORTH</div>
        <div class="label" style="left: 230px; top: 460px;">SOUTH</div>
        <div class="label" style="left: 420px; top: 235px;">EAST</div>
        <div class="label" style="left: 30px; top: 235px;">WEST</div>
        
        <!-- Traffic Info North -->
        <div class="traffic-info" style="left: 200px; top: 80px;">
            <div><strong>NORTH</strong>{'<span class="high-traffic"> (HIGH TRAFFIC)</span>' if state['high_traffic_road'] == 'north' else ''}</div>
            <div>Cars: {state['traffic_counts']['north']}</div>
            <div>Current: {state['green_timings']['north']['current']}s</div>
            <div>Previous: {state['green_timings']['north']['last']}s</div>
            <div class="bar"><div class="bar-fill" style="width: {min(state['traffic_counts']['north'] * 4, 140)}px;"></div></div>
        </div>
        
        <!-- Traffic Info South -->
        <div class="traffic-info" style="left: 200px; top: 380px;">
            <div><strong>SOUTH</strong>{'<span class="high-traffic"> (HIGH TRAFFIC)</span>' if state['high_traffic_road'] == 'south' else ''}</div>
            <div>Cars: {state['traffic_counts']['south']}</div>
            <div>Current: {state['green_timings']['south']['current']}s</div>
            <div>Previous: {state['green_timings']['south']['last']}s</div>
            <div class="bar"><div class="bar-fill" style="width: {min(state['traffic_counts']['south'] * 4, 140)}px;"></div></div>
        </div>
        
        <!-- Traffic Info East -->
        <div class="traffic-info" style="left: 350px; top: 200px;">
            <div><strong>EAST</strong>{'<span class="high-traffic"> (HIGH TRAFFIC)</span>' if state['high_traffic_road'] == 'east' else ''}</div>
            <div>Cars: {state['traffic_counts']['east']}</div>
            <div>Current: {state['green_timings']['east']['current']}s</div>
            <div>Previous: {state['green_timings']['east']['last']}s</div>
            <div class="bar"><div class="bar-fill" style="width: {min(state['traffic_counts']['east'] * 4, 140)}px;"></div></div>
        </div>
        
        <!-- Traffic Info West -->
        <div class="traffic-info" style="left: 50px; top: 200px;">
            <div><strong>WEST</strong>{'<span class="high-traffic"> (HIGH TRAFFIC)</span>' if state['high_traffic_road'] == 'west' else ''}</div>
            <div>Cars: {state['traffic_counts']['west']}</div>
            <div>Current: {state['green_timings']['west']['current']}s</div>
            <div>Previous: {state['green_timings']['west']['last']}s</div>
            <div class="bar"><div class="bar-fill" style="width: {min(state['traffic_counts']['west'] * 4, 140)}px;"></div></div>
        </div>
    </div>
</body>
</html>
    """
    return html

def main():
    st.set_page_config(page_title="Traffic Intersection Agent", layout="wide")
    
    # High traffic road is chosen randomly once per session (or on Reset)
    if 'HIGH_TRAFFIC_ROAD' not in st.session_state:
        st.session_state['HIGH_TRAFFIC_ROAD'] = random.choice(['north', 'south', 'east', 'west'])
    HIGH_TRAFFIC_ROAD = st.session_state['HIGH_TRAFFIC_ROAD']
    
    st.title("Adaptive Traffic Intersection Agent")
    st.markdown(f"**High Traffic Road:** {HIGH_TRAFFIC_ROAD.upper()}")
    
    # Initialize agent in session state
    if 'agent' not in st.session_state:
        st.session_state.agent = TrafficIntersectionAgent(high_traffic_road=HIGH_TRAFFIC_ROAD)
        st.session_state.running = False
        st.session_state.last_cycle_data = None
    
    # Control buttons
    col1, col2, col3 = st.columns([1, 1, 4])
    with col1:
        if st.button("Start" if not st.session_state.running else "Pause"):
            st.session_state.running = not st.session_state.running
            st.rerun()
    with col2:
        if st.button("Reset"):
            # Choose a new random high traffic road on reset
            st.session_state['HIGH_TRAFFIC_ROAD'] = random.choice(['north', 'south', 'east', 'west'])
            st.session_state.agent = TrafficIntersectionAgent(high_traffic_road=st.session_state['HIGH_TRAFFIC_ROAD'])
            st.session_state.running = False
            st.session_state.last_cycle_data = None
            st.rerun()
    
    # Display cycle number and status
    status_col1, status_col2 = st.columns(2)
    with status_col1:
        st.markdown(f"**Cycle Number:** {st.session_state.agent.cycle_number}")
    with status_col2:
        st.markdown(f"**Status:** {'🟢 Running' if st.session_state.running else '🔴 Paused'}")
    
    # Display last cycle analytics if available
    if st.session_state.last_cycle_data:
        with st.container():
            st.success(f"✅ Cycle {st.session_state.last_cycle_data.cycle_number} completed and validated!")
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("Total Cars", st.session_state.last_cycle_data.total_cars)
            with col2:
                st.metric("Avg Wait Time", f"{st.session_state.last_cycle_data.average_wait_time}s")
            with col3:
                st.metric("Efficiency Score", f"{st.session_state.last_cycle_data.efficiency_score}%")
    
    # Run simulation
    if st.session_state.running:
        # Run one cycle
        cycle_complete = st.session_state.agent.run_cycle()
        
        # Save to database only after complete cycle (all 4 signals)
        if cycle_complete:
            validated_data = save_to_database(st.session_state.agent)
            if validated_data:
                st.session_state.last_cycle_data = validated_data
        
        # Update visualization
        html = create_visualization_html(st.session_state.agent)
        components.html(html, height=600)
        
        # Wait 1 second then rerun
        time.sleep(1)
        st.rerun()
    else:
        # Show current state when paused
        html = create_visualization_html(st.session_state.agent)
        components.html(html, height=600)

if __name__ == "__main__":
    main()