import com.graphhopper.GHRequest;
import com.graphhopper.GHResponse;
import com.graphhopper.GraphHopper;
import com.graphhopper.config.CHProfile;
import com.graphhopper.config.Profile;
import com.graphhopper.config.TurnCostsConfig;
import com.graphhopper.util.DistanceCalcEarth;
import com.graphhopper.util.GHUtility;
import com.graphhopper.util.PointList;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.util.StringTokenizer;

// One local, persistent GraphHopper instance. No HTTP listener or request logs.
public class DrivingRoutes {
    static final double MAX_SNAP_METRES = 500;

    static double route(GraphHopper graph, double lat, double lon, double destLat, double destLon) {
        GHResponse response = graph.route(new GHRequest(lat, lon, destLat, destLon)
            .setProfile("car").putHint("instructions", false).putHint("calc_points", false));
        if (response.hasErrors()) return -1;
        var path = response.getBest();
        PointList points = path.getWaypoints();
        var earth = DistanceCalcEarth.DIST_EARTH;
        // A road far away from the requested point is not a usable arrival.
        if (points.size() != 2
            || earth.calcDist(lat, lon, points.getLat(0), points.getLon(0)) > MAX_SNAP_METRES
            || earth.calcDist(destLat, destLon, points.getLat(1), points.getLon(1)) > MAX_SNAP_METRES)
            return -1;
        return path.getDistance();
    }

    public static void main(String[] args) throws Exception {
        PrintStream output = System.out;
        System.setOut(System.err);
        var graph = new GraphHopper();
        graph.setOSMFile("jordan.osm.pbf");
        graph.setGraphHopperLocation("car-9.1");
        graph.setEncodedValuesString("car_access,car_average_speed");
        graph.setProfiles(new Profile("car").setTurnCostsConfig(TurnCostsConfig.car())
            .setCustomModel(GHUtility.loadCustomModelFromJar("car.json")));
        graph.getCHPreparationHandler().setCHProfiles(new CHProfile("car"));
        if (args.length == 1 && args[0].equals("prepare")) {
            graph.importOrLoad();
            graph.close();
            return;
        }
        graph.setAllowWrites(false);
        if (!graph.load()) throw new IllegalStateException("Run npm run roads:setup");
        // Each line is a request id, origin and a variable number of lat/lon pairs.
        // Return one distance in metres per destination, or -1 if unreachable.
        try (var input = new BufferedReader(new InputStreamReader(System.in))) {
            String line;
            while ((line = input.readLine()) != null) {
                StringTokenizer tokens = new StringTokenizer(line);
                String id = tokens.nextToken();
                double lat = Double.parseDouble(tokens.nextToken());
                double lon = Double.parseDouble(tokens.nextToken());
                var result = new StringBuilder(id);
                while (tokens.hasMoreTokens()) {
                    double destLat = Double.parseDouble(tokens.nextToken());
                    double destLon = Double.parseDouble(tokens.nextToken());
                    result.append(' ').append(route(graph, lat, lon, destLat, destLon));
                }
                output.println(result);
            }
        } finally {
            graph.close();
        }
    }
}
